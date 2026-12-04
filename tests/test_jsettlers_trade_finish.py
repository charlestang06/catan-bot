"""Fork the same incoming offer and resolve each response in the corrected engine."""

import json
from copy import deepcopy
from pathlib import Path

from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.incoming_trade_risk import protect_against_winning_trade
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.simulator import corrected_game


def test_acceptance_gives_the_proposer_longest_road_and_the_game():
    cases = Path(__file__).with_name("fixtures") / "gameplay-endgames.json"
    case = json.loads(cases.read_bytes())["city_trade_longest_road"]
    game = corrected_game()
    game.reset(case["board_seed"])
    for record in case["recorded_actions"][:319]:
        game.step(Action(**record))

    # A legal alternative to the recorded turn. After spending four wheat the
    # active player can win by trading sheep for brick, but cannot bank for it.
    sheep = (0, 0, 1, 0, 0)
    brick = (0, 1, 0, 0, 0)
    game.step(Action("MARITIME_TRADE", give=(0, 0, 0, 4, 0), receive=sheep))
    offer = TradeOffer("sheep-for-brick", 1, 2, sheep, brick)
    _assert_trade_fork(game, offer, "BUILD_ROAD")


def test_acceptance_funds_a_ninth_point_players_winning_city():
    game = corrected_game(cache_observations=True)
    game.reset(875020)
    players = [HeuristicPolicy(seat) for seat in range(4)]
    for _ in range(299):
        view = game.observe()
        game.step(players[view.player_id].act(view))
    assert game.observe().players[1].victory_points == 9
    offer = TradeOffer("wood-for-wheat", 1, 0, (1, 0, 0, 0, 0), (0, 0, 0, 1, 0))
    _assert_trade_fork(game, offer, "BUILD_CITY")


def _assert_trade_fork(game, offer, winning_build):
    incoming = game.offer_trade(offer)
    baseline = PlannerPolicy(exact_trades=False).act(incoming)
    guarded = protect_against_winning_trade(incoming, baseline)
    assert baseline.kind == "ACCEPT_TRADE"
    assert guarded.kind == "REJECT_TRADE"

    accepted = deepcopy(game)
    accepted.step(baseline)
    build = PlannerPolicy().act(accepted.observe())
    assert build.kind == winning_build
    win = accepted.step(build)
    assert win.terminated and win.winner == offer.proposer
    accepted.assert_resource_conservation()

    game.step(guarded)
    end = PlannerPolicy().act(game.observe())
    assert end.kind == "END_TURN"
    result = game.step(end)
    assert not result.terminated and result.winner is None
    assert game.observe().context.turn_owner != offer.proposer
    game.assert_resource_conservation()
