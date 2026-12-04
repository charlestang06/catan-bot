"""Check the default learned proposer, its guard, and the protected-pricing fallback."""

import gzip
import json
from pathlib import Path

import pytest
from test_road_building_finish import card_game

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from colonist_rl.planner.road_building_finish import find_road_building_finish
from colonist_rl.trades import validate_trade_offer

ROOT = Path(__file__).resolve().parents[1]


def test_learned_proposer_can_fund_a_road_from_a_real_league_hand():
    path = ROOT / "datasets/stac-decisions-v1/development/decisions.jsonl.gz"
    with gzip.open(path, "rt") as stream:
        row = next(
            row for row in map(json.loads, stream) if row["id"] == "s2-league5-game1:ordinary:25"
        )
    view = view_from_dict(row["observation"])
    protected = PlannerPolicy(learned_trades=False)
    assert protected.propose(view) is None
    assert protected.trade_identity == "protected-pricing-v1"
    assert PlannerPolicy(destination_planning=False).propose(view) is None
    assert PlannerPolicy(bank_settlement="selective").propose(view) is None
    v8 = PlannerPolicy()
    assert v8.identity == "public-planner-v8+fourth-seat-road-grant"
    offer = v8.propose(view)
    assert offer == PlannerPolicy(road_building_finish=False).propose(view)
    assert offer == LearnedTradePlanner().propose(view)
    assert offer == LearnedTradePlanner(destination_planning=False).propose(view)
    assert (offer.recipient, offer.give, offer.receive) == (1, (0, 0, 1, 0, 0), (0, 1, 0, 0, 0))
    assert validate_trade_offer(offer, view, view.context)


@pytest.mark.parametrize("case", ["winning", "nonwinning"])
def test_learned_proposer_keeps_a_proven_finish_and_an_incumbent_offer(case):
    path = ROOT / "docs/experiments/finish-protected-pricing" / f"{case}-root.json"
    view = view_from_dict(json.loads(path.read_bytes()))
    incumbent, learned = PlannerPolicy(learned_trades=False), PlannerPolicy()
    protected = incumbent.propose(view)
    assert (protected is None) == (case == "winning")
    assert learned.propose(view) == protected
    assert learned.act(view) == incumbent.act(view)


@pytest.mark.parametrize(
    ("hand", "recipient", "price"),
    [((0, 0, 1, 1, 3), 2, "priced"), ((0, 0, 2, 0, 1), 0, "choice")],
)
def test_both_real_price_paths_yield_to_a_proven_v8_road_building_win(hand, recipient, price):
    view = card_game(hand, extra_vp=1).observe()
    offer = LearnedTradePlanner(road_building_finish=False).propose(view)
    assert offer.offer_id.startswith(price + "-")
    assert (offer.recipient, offer.give, offer.receive) == (
        recipient,
        (0, 0, 1, 0, 0),
        (0, 0, 0, 1, 0),
    )
    assert validate_trade_offer(offer, view, view.context)
    route = find_road_building_finish(view)
    assert [move.kind for move in route] == ["PLAY_ROAD_BUILDING", "BUILD_ROAD"]
    v8 = LearnedTradePlanner()
    assert v8.propose(view) is None
    assert v8.act(view) is route[0]
