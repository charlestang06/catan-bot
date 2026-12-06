"""Local tensor and callback checks with a small synthetic public position."""

from dataclasses import replace

import numpy as np
import pytest
import torch

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    ZERO,
    Action,
    DecisionContext,
    Observation,
    PublicPlayer,
    TradeOffer,
)
from colonist_rl.dynamic_market import Quote, TurnHistory
from colonist_rl.neural_policy import POLICY_ID, load_policy, policy_identity
from colonist_rl.neural_policy.prices import TERMS, price_menu


class FixedPrior:
    """Isolate the three first-party heads from the separately installed external prior."""

    def __init__(self):
        self.calls = []
        self.closed = False

    def logits(self, view):
        self.calls.append("ordinary")
        return np.linspace(-1, 1, len(view.legal_actions), dtype=np.float32)

    def forward(self, view):
        self.calls.append("opening")
        return (
            np.linspace(-1, 1, len(view.legal_actions), dtype=np.float32),
            np.linspace(-0.5, 0.5, 1216, dtype=np.float32),
            np.array([0.2, 0.1, 0.4, 0.3], dtype=np.float32),
        )

    def close(self):
        self.closed = True


@pytest.fixture
def actor():
    with load_policy(prior=FixedPrior()) as policy:
        yield policy
    assert policy.prior.closed


def public_view():
    return Observation(
        player_id=0,
        board=BoardSpec.standard(42),
        rules=RulesConfig.standard(),
        context=DecisionContext(
            "PLAY_TURN", 0, 0, 7, turn_number=30, has_rolled=True, eligible_partners=(1, 2, 3)
        ),
        players=tuple(PublicPlayer(i, 3, n, 0) for i, n in enumerate((4, 6, 5, 3))),
        hand=(2, 1, 1, 0, 0),
        development=(0, 0, 0, 0, 0),
        roads=(),
        buildings=(),
        robber_tile=0,
        development_cards_remaining=25,
        legal_actions=(Action("BUILD_ROAD", target=5), Action("END_TURN")),
    )


def test_published_identity_and_checksum_are_verified(monkeypatch):
    import colonist_rl.neural_policy.actor as implementation

    assert policy_identity() == {
        "policy_id": POLICY_ID,
        "research_descriptor_sha256": "202f2c801987bef163c356a71e74479553737f09a79263bd54e1e460e2e943e8",
        "assets": {
            "weights.pt": "8db163358147414e0b9e156d8e19a49798ff44e3ab25bf8df8341d4ea3c03e06"
        },
    }
    monkeypatch.setattr(implementation, "_WEIGHT_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        load_policy(prior=FixedPrior())


def test_opening_and_ordinary_routes_use_their_own_prior_and_reset(actor):
    view = public_view()
    opening = replace(
        view,
        context=replace(view.context, kind="BUILD_INITIAL_SETTLEMENT"),
        legal_actions=tuple(Action("BUILD_SETTLEMENT", target=i) for i in (2, 16, 34)),
    )
    assert actor.act(opening) == opening.legal_actions[2]
    assert actor.act(view) == view.legal_actions[1]
    assert actor.act(view) == view.legal_actions[1]
    assert actor.prior.calls == ["opening", "ordinary", "ordinary"]
    assert len(actor.diagnostics()["calls"]) == 3
    assert actor.diagnostics()["p95_ms"] >= actor.diagnostics()["p50_ms"] > 0
    actor.begin_game()
    assert actor.diagnostics()["calls"] == []
    forced = replace(view, legal_actions=(Action("ROLL"),))
    assert actor.act(forced) is forced.legal_actions[0]
    assert actor.diagnostics()["forced"] == {"PLAY_TURN": 1}
    assert actor.prior.calls == ["opening", "ordinary", "ordinary"]


def test_prices_keep_order_and_apply_contact_masks_to_the_specific_price(actor):
    view = public_view()
    history = TurnHistory(2)
    original = price_menu(view, history)
    index = 0
    give, take = TERMS[original.ids[index]]
    attempted = frozenset(((1, give, take), (2, give, take)))
    reduced = price_menu(view, replace(history, attempted=attempted))
    assert list(original.ids) == list(reduced.ids)
    assert reduced.audience(index).eligible.tolist() == [False, False, True]
    assert reduced.audience(index + 1).eligible.tolist() == [True, True, True]
    removed = price_menu(
        view, replace(history, attempted=attempted, declined=frozenset(((3, give, take),)))
    )
    assert original.ids[index] not in removed.ids
    assert actor.propose_quote(view, TurnHistory(0)) is None
    assert actor.propose_quote(replace(view, hand=ZERO), history) is None
    offered = actor.propose_quote(view, history)
    assert offered is not None
    assert set(offered.audience) <= set(view.context.eligible_partners)
    assert all(n <= held for n, held in zip(offered.give, view.hand, strict=True))
    assert actor.prior.calls == []


def test_discard_reply_and_partner_use_their_legal_menus(actor):
    view = public_view()
    discard = replace(
        view,
        context=replace(view.context, kind="DISCARD", discard_remaining=2),
        legal_actions=(
            Action("DISCARD_RESOURCE", resource="WOOD"),
            Action("DISCARD_RESOURCE", resource="SHEEP"),
        ),
    )
    assert actor.act(discard) in discard.legal_actions
    quote = Quote("offer-7", 7, 30, 0, (1, 3), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
    assert actor.choose_partner(view, quote, ()) is None
    assert actor.choose_partner(view, quote, (3,)) in (3, None)
    with pytest.raises(ValueError, match="willing"):
        actor.choose_partner(view, quote, (2,))
    incoming = TradeOffer("incoming-7", 1, 0, quote.receive, quote.give)
    reply = replace(
        view,
        context=replace(view.context, kind="TRADE_RESPONSE", turn_owner=1, offer=incoming),
        legal_actions=(
            Action("ACCEPT_TRADE", offer_id=incoming.offer_id),
            Action("REJECT_TRADE", offer_id=incoming.offer_id),
        ),
    )
    assert actor.act(reply) in reply.legal_actions
    with pytest.raises(ValueError, match="pending quote"):
        actor.act(replace(reply, context=replace(reply.context, offer=None)))
    assert actor.prior.calls == []


def test_loading_preserves_rng_and_freezes_weights():
    state = torch.random.get_rng_state()
    with load_policy(prior=FixedPrior()) as actor:
        assert torch.equal(state, torch.random.get_rng_state())
        assert all(
            not p.requires_grad
            for module in (actor.graph, actor.opening, actor.heads)
            for p in module.parameters()
        )


def test_shuffling_public_seats_preserves_market_and_ordinary_inputs(actor, monkeypatch):
    from colonist_rl.contracts import ResourceBelief
    from colonist_rl.neural_policy import actor as implementation
    from colonist_rl.neural_policy.observations import native_seat_order
    from colonist_rl.neural_policy.projection import request

    original = public_view()
    players = tuple(replace(p, development_count=p.player_id) for p in original.players)
    beliefs = tuple(
        ResourceBelief(
            p.player_id, (p.resource_count, 0, 0, 0, 0), ZERO, (p.resource_count,) * 5, (0.0,) * 5
        )
        for p in players[1:]
    )
    view = replace(original, players=players, beliefs=beliefs)
    shuffled = replace(view, players=tuple(players[i] for i in (3, 0, 2, 1)))
    assert native_seat_order(view) is view
    assert native_seat_order(shuffled) == view
    assert request(shuffled, True) == request(view, True)
    captured = []
    choose = implementation._choose

    def capture(logits):
        captured.append(logits.clone())
        return choose(logits)

    monkeypatch.setattr(implementation, "_choose", capture)
    quote = Quote("offer-7", 7, 30, 0, (1, 3), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))

    def choices(position):
        return (
            actor.act(position),
            actor.propose_quote(position, TurnHistory(2)),
            actor.choose_partner(position, quote, (1, 3)),
        )

    canonical = choices(view)
    canonical_logits = list(captured)
    captured.clear()
    assert choices(shuffled) == canonical
    assert len(canonical_logits) >= 3
    assert all(torch.equal(a, b) for a, b in zip(captured, canonical_logits, strict=True))


def test_missing_rival_beliefs_have_an_explicit_prior_error():
    from colonist_rl.neural_policy.projection import request

    view = public_view()
    assert view.beliefs == ()
    with pytest.raises(ValueError, match="requires public resource beliefs for rival seat 1"):
        request(view, True)
