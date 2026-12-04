from dataclasses import replace

from test_v10_adaptive_market import Stock, position

from colonist_rl.contracts import Action
from colonist_rl.dynamic_market import Quote, QuoteRequest, TurnHistory
from colonist_rl.dynamic_play import Negotiation, dynamic_v9_player
from colonist_rl.v10_exchange_ladder import ExchangeLadder
from colonist_rl.v10_opponent_ladder import OpponentLadder


def _request(market, v, audience=(1, 2, 3)):
    request = QuoteRequest(audience, (1, 0, 0, 0, 0), (0, 0, 1, 1, 0))
    market._pending = v.context.version, v.context.turn_number, v.player_id, request
    return Quote(
        "q",
        v.context.version,
        v.context.turn_number,
        v.player_id,
        audience,
        request.give,
        request.receive,
    )


def test_only_addressed_settlement_and_explicit_refusal_update_the_named_seat_once():
    v = position()
    policy = OpponentLadder(Stock())
    assert all(policy._offset(seat) == 0 for seat in (1, 2, 3))
    q = _request(policy, v)
    policy.observe_quote_receipt(q, 2, settled=False)
    policy.observe_quote_receipt(q, 1, settled=True)
    policy.observe_quote_receipt(q, 2, settled=False)
    policy.observe_quote_receipt(q, 0, settled=False)
    assert policy._offset(1) > 0 > policy._offset(2)
    assert policy._offset(3) == 0
    assert policy.research_changes == {"observed_refusals": 1, "observed_settlements": 1}
    next_view = replace(
        v,
        context=replace(
            v.context, version=v.context.version + 2, turn_number=v.context.turn_number + 4
        ),
    )
    policy.propose_quote(next_view, TurnHistory(3))
    assert policy._offset(1) > 0 > policy._offset(2)
    policy.observe_quote_receipt(q, 3, settled=True)
    assert policy._offset(3) == 0
    assert OpponentLadder(Stock())._offset(1) == 0


def test_game_driver_delivers_no_label_for_willing_but_unselected_or_silent_recipients():
    policy = OpponentLadder(Stock())
    q = _request(policy, position())

    # Two declared willingnesses and one refusal are public. Only the selected settlement
    # and explicit refusal change the per-seat estimate.
    class Market:
        active = q

        def respond(self, quote, seat, action):
            return None

        def willing(self, quote):
            return [1, 3]

        def select(self, quote, proposer, partner):
            assert partner == 1
            self.active = None
            return object()

    negotiation = Negotiation.__new__(Negotiation)
    negotiation.market = Market()
    negotiation.quote = q
    negotiation.policy = policy
    negotiation.owner_view = position()
    negotiation._order = [3, 2, 1]
    negotiation.replies = []
    negotiation.paid = None
    negotiation.respond(Action("ACCEPT_TRADE"))
    assert policy._offset(3) == 0
    negotiation.respond(Action("REJECT_TRADE"))
    assert policy._offset(2) < 0 and policy._offset(1) == 0
    negotiation.respond(Action("ACCEPT_TRADE"))
    assert policy._offset(3) == 0 < policy._offset(1)
    assert negotiation.done


def test_matches_plain_cold_and_reprices_only_available_hand_within_budget():
    v = position()
    plain, learner = ExchangeLadder(Stock()), OpponentLadder(Stock())
    h = TurnHistory(3)
    cold = learner.propose_quote(v, h)
    assert cold == plain.propose_quote(v, h)
    assert learner.research_changes["matched_offer_opportunities"] == 1
    q = _request(learner, v)
    learner.observe_quote_receipt(q, 1, settled=True)
    assert learner.propose_quote(v, TurnHistory(0)) is None
    hand = replace(
        v, hand=(0, 0, 0, 0, 0), context=replace(v.context, version=v.context.version + 1)
    )
    assert learner.propose_quote(hand, h) is None
    assert learner.propose_quote(v, TurnHistory(1)) == plain.propose_quote(v, TurnHistory(1))
    refused = frozenset((s, cold.give, cold.receive) for s in cold.audience)
    current = learner.propose_quote(v, TurnHistory(2, refused, attempted=refused))
    assert current != cold


def test_shadow_counts_later_real_histories_and_overlapping_changes():
    v = position()
    p = dynamic_v9_player("v10-opponent-ladder")
    assert type(p) is OpponentLadder
    q = QuoteRequest((1, 2, 3), (1, 0, 0, 0, 0), (0, 1, 0, 1, 0))
    r = QuoteRequest((2, 1), (1, 0, 0, 0, 0), (0, 0, 0, 2, 0))
    p._record_opportunity(v, r, q, TurnHistory(3))
    p._record_opportunity(v, q, q, TurnHistory(2))
    p._record_opportunity(
        replace(v, context=replace(v.context, turn_number=v.context.turn_number + 4)),
        None,
        r,
        TurnHistory(3),
    )
    c = p.research_changes
    assert (
        c["matched_offer_opportunities"],
        c["changed_opportunities"],
        c["changed_price"],
        c["changed_audience"],
        c["changed_recipient_order"],
    ) == (3, 2, 1, 1, 1)
    assert (
        c["first_changes"],
        c["later_changes"],
        c["opportunities_after_first_change"],
        c["followup_opportunities_on_changed_turn"],
        c["withheld_offers"],
    ) == (1, 1, 2, 1, 1)


def test_analysis_refuses_a_different_package_before_loading_results(monkeypatch):
    import json
    import runpy
    from pathlib import Path

    import pytest

    directory = Path(__file__).resolve().parents[1] / "docs/experiments/v10-opponent-ladder"
    verifier = runpy.run_path(str(directory / "report.py"))["verify_inputs"]
    protocol = json.loads((directory / "protocol.json").read_bytes())
    monkeypatch.setitem(
        verifier.__globals__, "identity", lambda: {**protocol["runtime"], "source": "changed"}
    )
    with pytest.raises(ValueError, match="frozen study"):
        verifier(protocol)
    from hashlib import sha256
    from random import Random

    selected = []
    for field in protocol["fields"]:
        manifest = (
            directory.parent / "v10-strength" / "inputs" / "opponent-ladder" / f"{field}.json"
        )
        assert sha256(manifest.read_bytes()).hexdigest() == protocol["manifests_sha256"][field]
        selected.extend(json.loads(manifest.read_bytes())["boards"])
    assert selected == Random(protocol["board_seed"]).sample(range(*protocol["range"]), 15)
