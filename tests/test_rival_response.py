"""Trade counterfactuals on the actual public port offer and the normal planner entry points."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl import cli
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.planner import PlannerPolicy, RivalResponsePlanner
from colonist_rl.planner.rival_response import trade_exposure

FIXTURE = Path(__file__).parent / "fixtures/rival_purchase_port_offer.json.gz"


@pytest.fixture
def port():
    with gzip.open(FIXTURE) as stream:
        return view_from_dict(json.load(stream))


def test_public_offer_prices_the_same_seat_with_and_without_the_wood(port):
    exposure = trade_exposure(port, port.context.offer)
    assert exposure.rival == 2 and exposure.site == 47
    assert exposure.before == 0 and exposure.after > 0.85
    # Moving the rival's entire network out of reach removes this decision.
    no_roads = replace(port, roads=tuple(r for r in port.roads if r.owner != 2))
    assert trade_exposure(no_roads, port.context.offer) is None


def test_declining_uses_the_legal_response_and_is_idempotent(port, monkeypatch):
    accept, reject = (
        next(a for a in port.legal_actions if a.kind == k) for k in ("ACCEPT_TRADE", "REJECT_TRADE")
    )
    monkeypatch.setattr(PlannerPolicy, "act", lambda self, view: accept)
    policy = RivalResponsePlanner(road_decisions=False)
    assert policy.act(port) is reject and policy.act(port) is reject
    assert policy.changes == {"trade_response": 1}
    assert policy.last_change["rival"] == 2 and policy.last_change["site"] == 47
    assert RivalResponsePlanner(trade_responses=False, road_decisions=False).act(port) is accept


def test_release_trade_floor_still_applies(port):
    ordinary = PlannerPolicy()
    policy = RivalResponsePlanner()
    stock = ordinary.act(port)
    assert stock.kind == "REJECT_TRADE" and policy.act(port) is stock and not policy.changes


def test_dont_withhold_a_trade_that_can_win_for_the_focal_seat(port):
    result = replace(
        port,
        players=tuple(
            replace(p, victory_points=9) if p.player_id == port.player_id else p
            for p in port.players
        ),
        hand=(1, 1, 0, 1, 3),
    )
    # Sending wood yields the two wheat and three ore for the tenth point.
    assert trade_exposure(result, result.context.offer) is None


def test_outgoing_offer_gets_the_recipient_direction_and_a_roll(port, monkeypatch):
    incoming = port.context.offer
    offer = replace(
        incoming,
        proposer=port.player_id,
        recipient=incoming.proposer,
        give=incoming.receive,
        receive=incoming.give,
    )
    view = replace(
        port,
        context=replace(
            port.context,
            kind="PLAY_TURN",
            turn_owner=port.player_id,
            offer=None,
            eligible_partners=(incoming.proposer,),
        ),
        legal_actions=(Action("END_TURN"),),
    )
    from colonist_rl.planner import rival_response

    original = rival_response.forecast_rival_purchase
    calls = []

    def observe(v, seat, **kwargs):
        calls.append((seat, kwargs))
        return original(v, seat, **kwargs)

    monkeypatch.setattr(rival_response, "forecast_rival_purchase", observe)
    monkeypatch.setattr(PlannerPolicy, "propose", lambda self, v: offer)
    policy = RivalResponsePlanner(road_decisions=False)
    chosen = policy.propose(view)
    assert len(calls) == 2 and all(s == incoming.proposer and k["rolls"] == 1 for s, k in calls)
    assert calls[0][1]["required"] == calls[1][1]["give"] == offer.receive
    assert calls[1][1]["receive"] == offer.give
    assert policy.propose(view) is chosen and len(calls) == 2


def test_evaluation_flag_and_cli_validation():
    assert (
        cli.parser()
        .parse_args(["simulate", "--candidate", "planner", "--rival-purchases"])
        .rival_purchases
    )
    with pytest.raises(SystemExit):
        cli.main(["simulate", "--candidate", "heuristic", "--rival-purchases"])
    with pytest.raises(ValueError, match="rival_purchases"):
        evaluate_blocks(board_seeds=[1], candidate="heuristic", rival_purchases=True)
    result = evaluate_blocks(
        board_seeds=[5], candidate="planner", max_game_steps=2, rival_purchases=True
    )
    assert all("rival_purchase_changes" in r for r in result["outcomes"])
