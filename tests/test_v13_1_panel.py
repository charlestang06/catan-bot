from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from catan_bot import v9_research
from catan_bot.contracts import Action
from catan_bot.evaluation import evaluate_blocks
from catan_bot.v13_1 import panel


def test_live_candidates_require_public_market_and_cannot_be_opponents():
    spec = {
        "version": 1, "hypothesis": "V13.1 improves early expansion",
        "role": "smoke", "boards": [901],
        "arms": {"control": "colonist-v13", "candidate": "colonist-v13.1"},
        "reference": "control", "opponent_lineup": ["heuristic"] * 3,
        "max_game_steps": 20,
    }
    with pytest.raises(ValueError, match="counteroffer"):
        v9_research.validate(spec)
    spec.update(v9_research.PUBLIC_COUNTER_TABLE)
    assert v9_research.validate(spec) is spec
    spec["opponent_lineup"][0] = "colonist-v13"
    with pytest.raises(ValueError, match="opponents"):
        v9_research.validate(spec)


def test_all_four_seats_use_own_public_views_and_cleanup_on_step_cap(monkeypatch):
    closed = []

    @contextmanager
    def create(version):
        assert version == "v13.1"

        def factory(seat):
            def act(view):
                assert view.player_id == seat
                assert view.bank is not None
                return view.legal_actions[0]

            closed.append(("created", seat))
            return SimpleNamespace(
                act=act, propose_quote=lambda *_: None, exact_offers=True,
                replay_identity={"scorer": {"checkpoint_sha256": "verified"}},
            )

        try:
            yield factory
        finally:
            closed.append("closed")

    monkeypatch.setattr(panel, "v13_live_policy", create)
    rows = []
    report = evaluate_blocks(candidate="colonist-v13.1", board_seeds=[901],
                             max_game_steps=16, on_game_end=rows.append)
    assert report["unresolved_games"] == 4 and report["win_rate"] is None
    assert closed == [item for seat in range(4) for item in (("created", seat), "closed")]
    assert all(row["third_site_roll"] is None for row in rows)


def test_simulator_discard_batch_consumed_once():
    calls = []

    def discard(view):
        calls.append(view)
        return Action("DISCARD_BATCH", give=(1, 1, 0, 0, 0))

    player = panel.PanelSeat(SimpleNamespace(discard=discard))
    wood, brick = (Action("DISCARD_RESOURCE", resource=r) for r in ("WOOD", "BRICK"))
    view = SimpleNamespace(context=SimpleNamespace(kind="DISCARD", discard_remaining=2),
                           legal_actions=(wood, brick))
    assert player.act(view) == wood
    view.context.discard_remaining = 1
    assert player.act(view) == brick
    assert calls == [view]


def test_payment_at_revised_price_is_bound_to_one_original_invitation():
    from catan_bot.dynamic_counteroffers import CounterEvent
    from catan_bot.dynamic_market import Event, Quote

    wood, ore = (1, 0, 0, 0, 0), (0, 0, 0, 0, 1)
    parent = Quote("q", 1, 1, 0, (1, 2, 3), wood, (0, 0, 0, 0, 2))
    price = Quote("new", 1, 1, 0, (1,), wood, ore)
    events = [
        Event(parent, "posted", 0), Event(parent, "willing", 2), Event(parent, "willing", 3),
        Event(parent, "countered", 1),
        CounterEvent(parent, "counter_selected", 0, price.for_seat(1)), Event(price, "settled", 1),
    ]
    assert panel.invitation_results(events, 0) == {
        "1:2": {"posted": 1, "willing": 1, "countered": 1, "paid_counter": 1},
    }
    assert not panel.invitation_results(events, 2)


def test_live_summary_counts_payments_per_post_and_suppresses_unresolved_results():
    spec = {
        "boards": [909], "reference": "v13",
        "arms": {"v13": "colonist-v13", "new": "colonist-v13.1"},
    }
    blocks = {}
    for arm in spec["arms"]:
        blocks[arm, 909] = {"rows": [
            {
                "seat": seat, "terminated": True, "truncated": False, "won": False,
                "focal_offers": seat if arm == "new" else 0,
                "focal_offers_accepted": int(arm == "new" and seat == 3),
                "focal_deal_turns_with_later_purchase": int(arm == "new" and seat == 3),
                "stranded_rolls_before_third_site": seat,
                "colonist_receipt": {"buyer_reviews": {"model_unavailable": int(seat == 2)}},
            }
            for seat in range(4)
        ]}
    result = v9_research.summarize(spec, blocks)["comparisons"]["new"]["invitations"]
    assert result["v13"]["conversion"] is None
    assert result["new"] == {
        "posted": 6, "paid": 1, "conversion": 1 / 6, "turns_with_purchase_after_deal": 1,
        "stranded_rolls": 6, "scorer_unavailable": 1,
    }
    blocks["new", 909]["rows"][2].update(terminated=False, truncated=True, won=None)
    comparison = v9_research.summarize(spec, blocks)["comparisons"]["new"]
    assert comparison["unresolved_pairs"] == 1 and "invitations" not in comparison
