import json
from dataclasses import replace

import pytest

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.cli import main
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    Road,
)
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.planner.goal_trade import GoalTradePlannerPolicy
from colonist_rl.trades import validate_trade_offer

WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)


def _view():
    board = BoardSpec.standard(seed=7)
    # Give both rivals open settlement sites well away from the focal city.
    edges = [i for i, edge in enumerate(board.edges) if min(edge) >= 35]
    hands = ((1, 0, 0, 2, 2), (0, 1, 1, 0, 1), (0, 1, 1, 1, 1), (0,) * 5)
    return Observation(
        player_id=0,
        board=board,
        rules=RulesConfig.standard(),
        context=DecisionContext(
            "PLAY_TURN", 0, 0, 24, has_rolled=True, eligible_partners=(1, 2, 3)
        ),
        players=tuple(PublicPlayer(i, 9 if i == 2 else 2, sum(h), 0) for i, h in enumerate(hands)),
        hand=hands[0],
        development=(0,) * 5,
        buildings=(Building(0, 0),),
        roads=(Road(edges[0], 1), Road(edges[-1], 2)),
        robber_tile=0,
        legal_actions=(Action("END_TURN"),),
        beliefs=tuple(ResourceBelief(i, h, h, h, (0,) * 5, True) for i, h in enumerate(hands) if i),
    )


def test_proposer_asks_for_third_ore_without_feeding_the_leaders_settlement():
    view = _view()
    policy = GoalTradePlannerPolicy()
    assert policy.trade_identity == "goal-directed-one-for-one-v1"
    offer = policy.propose(view)

    assert offer is not None
    assert (offer.recipient, offer.give, offer.receive) == (1, WOOD, ORE)
    assert validate_trade_offer(offer, view, view.context)


def test_proposer_declines_when_the_only_partner_would_gain_a_winning_settlement():
    view = _view()
    view = replace(view, context=replace(view.context, eligible_partners=(2,)))
    assert GoalTradePlannerPolicy().propose(view) is None


def test_proposer_prefers_the_partner_who_can_make_use_of_the_offer():
    view = _view()
    # Both can pay ore. Player 2 can now finish a settlement without winning.
    players = tuple(replace(p, victory_points=2) for p in view.players)
    offer = GoalTradePlannerPolicy().propose(replace(view, players=players))
    assert offer is not None
    # Even here the bot prefers the mutually useful deal that grants fewer points.
    assert offer.recipient == 1
    # Take player 1's settlement route away: only player 2 stands to benefit.
    view = replace(view, players=players, roads=(view.roads[1],))
    offer = GoalTradePlannerPolicy().propose(view)
    assert offer is not None
    assert offer.recipient == 2


def test_proposer_keeps_both_wheat_needed_for_the_city():
    view = replace(_view(), hand=(0, 0, 0, 2, 2))
    assert GoalTradePlannerPolicy().propose(view) is None


def test_proposer_abstains_when_a_legal_bank_trade_already_unlocks_the_city():
    trade = Action("MARITIME_TRADE", give=(2, 0, 0, 0, 0), receive=ORE)
    view = replace(_view(), hand=(2, 0, 0, 2, 2), legal_actions=(Action("END_TURN"), trade))

    assert GoalTradePlannerPolicy().propose(view) is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("has_rolled", False),
        ("free_roads", 1),
        ("turn_owner", 1),
    ],
)
def test_proposer_only_uses_a_normal_rolled_own_turn(field, value):
    view = _view()
    view = replace(view, context=replace(view.context, **{field: value}))
    assert GoalTradePlannerPolicy().propose(view) is None


def test_evaluation_rejects_goal_trades_when_all_offers_are_disabled():
    with pytest.raises(ValueError, match="planner_trades requires"):
        evaluate_blocks(board_seeds=[413], candidate="planner", no_offers=True, planner_trades=True)


@pytest.mark.parametrize("flags", [(), ("--planner-trades",)], ids=["default", "explicit"])
def test_simulate_routes_priced_planner_offers_and_acceptances(capsys, monkeypatch, flags):
    from colonist_rl.planner import PlannerPolicy
    from colonist_rl.simulator import FourPlayerGame

    offers = []
    proposals = []
    submit = FourPlayerGame.offer_trade
    propose = PlannerPolicy.propose

    def record_proposal(policy, view):
        offer = propose(policy, view)
        if view.player_id == 0 and offer is not None:
            proposals.append(offer)
        return offer

    def record_offer(game, offer):
        result = submit(game, offer)
        if offer.proposer == 0:
            offers.append(offer)
        return result

    monkeypatch.setattr(FourPlayerGame, "offer_trade", record_offer)
    monkeypatch.setattr(PlannerPolicy, "propose", record_proposal)
    status = main(
        [
            "simulate",
            "--candidate",
            "planner",
            *flags,
            "--games",
            "1",
            "--seed",
            "189201001",
        ]
    )

    assert status == 0
    result = json.loads(capsys.readouterr().out)
    assert 0 < result["focal_offers_accepted"] <= result["focal_offers"]
    assert len(offers) == result["focal_offers"]
    assert offers == proposals
    assert (
        result["candidate_identity"]
        == "public-planner-v8+fourth-seat-road-grant+protected-pricing+conditional-logit-road-dev-v1+exact-need-v1"
    )


def test_proposer_declines_when_the_trade_funds_a_winning_city_and_settlement():
    view = _view()
    own = (0, 1, 1, 1, 1)
    partner = (2, 1, 1, 3, 2)
    view = replace(
        view,
        hand=own,
        buildings=(Building(0, 1),),
        roads=(Road(view.roads[0].edge, 0), Road(view.roads[1].edge, 1)),
        context=replace(view.context, eligible_partners=(1,)),
        players=(
            PublicPlayer(0, 2, sum(own), 0),
            PublicPlayer(1, 8, sum(partner), 0),
            PublicPlayer(2, 2, 0, 0),
            PublicPlayer(3, 2, 0, 0),
        ),
        beliefs=(ResourceBelief(1, partner, partner, partner, (0,) * 5, True),),
    )

    assert GoalTradePlannerPolicy().propose(view) is None


def test_simulate_can_disable_focal_planner_offers(capsys):
    status = main(
        [
            "simulate",
            "--candidate",
            "planner",
            "--no-planner-trades",
            "--games",
            "1",
            "--seed",
            "189201001",
            "--max-game-steps",
            "160",
        ]
    )

    assert status == 0
    result = json.loads(capsys.readouterr().out)
    assert result["candidate_identity"] == "public-planner-v8+fourth-seat-road-grant"
    assert "focal_offers" not in result
