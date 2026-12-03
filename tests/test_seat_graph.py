from dataclasses import replace

import pytest
import torch
from torch.nn import functional as F

from colonist_rl.contracts import Action, ResourceBelief, TradeOffer
from colonist_rl.seat_graph import SeatGraphPolicy
from colonist_rl.simulator import corrected_game


@pytest.fixture(scope="module")
def model():
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(47)
        policy = SeatGraphPolicy(hidden_size=24)
    yield policy
    torch.set_num_threads(threads)


@pytest.fixture(scope="module")
def root():
    game = corrected_game()
    view = game.reset(413)
    for _ in range(4):
        view = game.step(view.legal_actions[0]).observation
    assert view.buildings and view.roads and len(view.legal_actions) > 2
    return view


def test_real_setup_normalization_permutation_and_backprop(model, root):
    out = model(root)
    count = len(root.legal_actions)
    assert out.logits.shape == (count,)
    assert out.win_logits.shape == (4,) and out.action_win_logits.shape == (count, 4)
    assert out.aux_logits.shape == (count, 5) and out.memory.shape == (4, 24)
    torch.testing.assert_close(out.logits.softmax(0).sum(), torch.tensor(1.0))
    torch.testing.assert_close(out.win_logits.softmax(0).sum(), torch.tensor(1.0))
    torch.testing.assert_close(out.action_win_logits.softmax(-1).sum(-1), torch.ones(count))
    reverse = model(replace(root, legal_actions=root.legal_actions[::-1]))
    for field in ("logits", "action_win_logits", "aux_logits"):
        torch.testing.assert_close(getattr(reverse, field).flip(0), getattr(out, field))
    chosen, memory = model.act(root)
    assert chosen is root.legal_actions[out.logits.argmax()] and not memory.requires_grad
    model.zero_grad()
    loss = -out.logits.log_softmax(0)[0] - out.win_logits.log_softmax(0)[1]
    loss -= out.action_win_logits[0].log_softmax(0)[1]
    loss += F.binary_cross_entropy_with_logits(out.aux_logits[0], torch.ones(5))
    loss.backward()
    for module in (
        model.node_in,
        model.belief_in,
        model.board_attention,
        model.seat_attention,
        model.recurrent,
        model.win_key,
        model.aux,
    ):
        assert any(
            p.grad is not None and p.grad.isfinite().all() and p.grad.abs().sum() > 0
            for p in module.parameters()
        )
    empty = model(replace(root, legal_actions=()))
    assert empty.logits.shape == (0,) and empty.action_win_logits.shape == (0, 4)
    assert empty.aux_logits.shape == (0, 5) and empty.win_logits.shape == (4,)


def test_clockwise_identity_survives_absolute_id_rotation_and_record_reordering(model, root):
    def rotate(seat):
        return None if seat is None else (seat + 1) % 4

    ctx = root.context
    rotated = replace(
        root,
        player_id=rotate(root.player_id),
        context=replace(
            ctx,
            actor=rotate(ctx.actor),
            turn_owner=rotate(ctx.turn_owner),
            eligible_partners=tuple(map(rotate, ctx.eligible_partners)),
        ),
        players=tuple(replace(p, player_id=rotate(p.player_id)) for p in reversed(root.players)),
        buildings=tuple(replace(b, owner=rotate(b.owner)) for b in root.buildings),
        roads=tuple(replace(r, owner=rotate(r.owner)) for r in root.roads),
        beliefs=tuple(replace(b, player_id=rotate(b.player_id)) for b in root.beliefs),
        legal_actions=tuple(replace(a, partner=rotate(a.partner)) for a in root.legal_actions),
        events=tuple(
            replace(e, actor=rotate(e.actor), recipient=rotate(e.recipient)) for e in root.events
        ),
    )
    original, moved = model(root), model(rotated)
    for field in ("logits", "win_logits", "action_win_logits", "aux_logits", "memory"):
        torch.testing.assert_close(getattr(original, field), getattr(moved, field))


def test_offer_recipient_terms_and_source_legality(model, root):
    seat = root.player_id
    partners = tuple((seat + i) % 4 for i in (1, 2, 3))
    ctx = replace(
        root.context,
        kind="PLAY_TURN",
        actor=seat,
        turn_owner=seat,
        has_rolled=True,
        eligible_partners=partners,
    )
    view = replace(root, context=ctx, hand=(2, 2, 0, 0, 0), legal_actions=(Action("END_TURN"),))
    give, want = (1, 0, 0, 0, 0), (0, 0, 0, 1, 0)
    a = TradeOffer("a", seat, partners[0], give, want)
    b = replace(a, offer_id="b", recipient=partners[1])
    c = replace(a, offer_id="c", receive=(0, 0, 0, 0, 1))
    offers = (a, b, c)
    result = model(view, offers=offers)
    reordered = model(view, offers=offers[::-1])
    assert result.logits.shape == (4,)
    torch.testing.assert_close(result.logits, reordered.logits[[0, 3, 2, 1]])
    for i in (2, 3):
        assert not torch.allclose(result.action_win_logits[1], result.action_win_logits[i])
    for invalid in (replace(c, give=(0, 0, 1, 0, 0)), replace(c, proposer=partners[0])):
        with pytest.raises(ValueError, match="outgoing offer"):
            model(view, offers=(invalid,))
    with pytest.raises(ValueError, match="outgoing offer"):
        model(replace(view, context=replace(ctx, free_roads=1)), offers=(a,))

    def respond(proposer):
        incoming = replace(a, proposer=proposer, recipient=seat)
        return model(
            replace(
                view,
                context=replace(ctx, kind="TRADE_RESPONSE", turn_owner=proposer, offer=incoming),
                legal_actions=(
                    Action("ACCEPT_TRADE", offer_id="a"),
                    Action("REJECT_TRADE", offer_id="a"),
                ),
            )
        )

    assert not torch.allclose(respond(partners[0]).aux_logits, respond(partners[1]).aux_logits)


def test_distinguishes_untracked_and_partial_hand_evidence(model, root):
    rival = (root.player_id + 1) % 4
    base = replace(
        root,
        beliefs=(),
        players=tuple(
            replace(p, resource_count=3) if p.player_id == rival else p for p in root.players
        ),
    )
    belief = ResourceBelief(
        rival, (1.5, 1.5, 0, 0, 0), (0, 0, 0, 0, 0), (3, 3, 0, 0, 0), (0.25, 0.25, 0, 0, 0)
    )
    narrow = replace(belief, lower=(1, 1, 0, 0, 0), upper=(2, 2, 0, 0, 0))
    coarse = model(replace(base, beliefs=(belief,)))
    assert not torch.allclose(model(base).memory, coarse.memory)
    assert not torch.allclose(model(replace(base, beliefs=(narrow,))).memory, coarse.memory)


def test_observer_history_matches_explicit_recurrence(model, root):
    later = replace(root, context=replace(root.context, version=root.context.version + 2))
    expected = model(later, model(root).memory)
    actual = model.forward_history([root, later])
    torch.testing.assert_close(expected.logits, actual.logits)
    assert not torch.allclose(actual.logits, model(later).logits)
    with pytest.raises(ValueError, match="chronological"):
        model.forward_history([root, later, root])
    with pytest.raises(ValueError, match="one observer"):
        model.forward_history([root, replace(later, player_id=(root.player_id + 1) % 4)])
