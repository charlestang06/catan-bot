"""Protect proven turns while preserving ordinary priced offers."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.planner import PlannerPolicy, priced_trade
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.trades import validate_trade_offer

_FIXTURES = Path(__file__).resolve().parents[1] / "docs/experiments/finish-protected-pricing"


def _view(stem):
    return view_from_dict(json.loads((_FIXTURES / f"{stem}-root.json").read_text()))


def test_priced_proposal_preserves_proven_bank_then_longest_road():
    view = _view("winning")
    old = priced_trade.propose_priced_trade(view)
    assert (old.recipient, old.give, old.receive) == (1, (0, 1, 0, 1, 0), (0, 0, 0, 0, 1))
    assert immediate_win_action(view) is None
    proof = search_turn_win(view).proof
    assert [a.kind for a in proof.route] == ["MARITIME_TRADE", "BUILD_ROAD"]
    assert proof.route[1].target == 23
    assert priced_trade.propose_protected_priced_trade(view) is None

    decision = priced_trade.protected_priced_trade_decision(view)
    assert decision.offer is None
    assert decision.blocked_offer == old
    assert decision.winning_route == proof.route
    policy = PlannerPolicy()
    assert policy.propose(view) is None
    assert policy.propose(view) is None
    assert policy.act(view) is proof.action


def test_two_for_one_city_offer_requires_a_partner_at_or_below_our_public_score():
    view = _view("nonwinning")
    assert search_turn_win(view).proof is None
    policy = PlannerPolicy()
    # The original seller and both alternatives are one public point ahead.
    assert policy.propose(view) is None
    assert [p.victory_points for p in view.players] == [5, 6, 6, 6]
    old = PlannerPolicy(exact_trades=False).propose(view)
    view = replace(
        view,
        players=tuple(
            replace(p, victory_points=5) if p.player_id == 2 else p for p in view.players
        ),
    )
    offer = policy.propose(view)
    assert offer == old
    assert offer == priced_trade.propose_priced_trade(view)
    assert (offer.recipient, offer.give, offer.receive) == (2, (2, 0, 0, 0, 0), (0, 0, 0, 0, 1))
    assert validate_trade_offer(offer, view, view.context)

    decision = priced_trade.protected_priced_trade_decision(view)
    assert decision.offer == offer
    assert decision.blocked_offer is None and not decision.winning_route


def test_winning_knight_suppresses_price_even_without_a_legal_city_or_settlement():
    view = _view("winning")
    actor = view.player_id
    players = tuple(
        replace(p, played_knights=2) if p.player_id == actor else p for p in view.players
    )
    knight = Action("PLAY_KNIGHT_CARD")
    view = replace(
        view,
        players=players,
        development=(1, *view.development[1:]),
        legal_actions=(knight, *view.legal_actions),
    )
    assert immediate_win_action(view) is knight
    policy = PlannerPolicy()
    assert priced_trade.propose_priced_trade(view) is None
    assert policy.propose(view) is None
    assert policy.act(view) is knight


@pytest.mark.parametrize("context_change", [{"has_rolled": False}, {"eligible_partners": ()}])
def test_proposal_stays_disabled_outside_the_trade_window(context_change):
    view = _view("nonwinning")
    closed = replace(view, context=replace(view.context, **context_change))
    assert priced_trade.propose_protected_priced_trade(closed) is None


def test_proposal_revalidates_but_never_consumes_a_carried_finish():
    board = replace(BoardSpec.from_hexes(((0, 0),)), ports=(Port((0, 1), "SHEEP", 2),))
    hand = (1, 0, 6, 2, 0)
    ore = Action("MARITIME_TRADE", give=(0, 0, 2, 0, 0), receive=(0, 0, 0, 0, 1))
    trades = (replace(ore, receive=(1, 0, 0, 0, 0)), replace(ore, receive=(0, 0, 0, 1, 0)), ore)
    end = Action("END_TURN")
    view = Observation(
        player_id=0,
        board=board,
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 1, 4, has_rolled=True, eligible_partners=(1,)),
        players=(
            PublicPlayer(0, 9, sum(hand), 0, roads_left=13, settlements_left=4),
            PublicPlayer(1, 2, 19, 0),
            PublicPlayer(2, 2, 0, 0),
            PublicPlayer(3, 2, 0, 0),
        ),
        hand=hand,
        development=(0,) * 5,
        buildings=(Building(0, 0),),
        roads=(Road(0, 0), Road(1, 0)),
        robber_tile=0,
        legal_actions=(*trades, end),
        bank=(18, 0, 13, 17, 19),
    )
    planner = PlannerPolicy()
    assert planner.act(view) is ore
    # The three planned receipts fund a city. After the first, the current menu
    # certifies only one more ore, while the previous visible bank certified both.
    after = replace(
        view,
        context=replace(view.context, version=2),
        players=(replace(view.players[0], resource_count=8), *view.players[1:]),
        hand=(1, 0, 4, 2, 1),
        bank=None,
        legal_actions=(*trades, Action("BUY_DEVELOPMENT_CARD"), end),
    )
    assert search_turn_win(after).proof is None
    assert priced_trade.propose_priced_trade(after) is not None
    stale = replace(after, context=replace(after.context, version=4))
    assert planner.propose(stale) == priced_trade.propose_priced_trade(stale)
    assert planner.propose(after) is None
    assert planner.propose(after) is None
    assert planner.act(after) is ore


@pytest.mark.gameplay
def test_protected_policy_uses_normal_full_game_offer_dispatch():
    from colonist_rl.race_action_effects import _key
    from tools.joint_strategy_match import ChanceTape, new_match

    board, seat = 189201001, 0
    driver = new_match(board, seat, "heuristics")
    tape = ChanceTape(_key(board, 27192, seat), driver, reuse_observations=True)
    policy = PlannerPolicy()
    while True:
        driver.maybe_offer(focal_policy=policy)
        view = driver.view
        action = policy.act(view) if view.player_id == seat else driver.opponent_action()
        assert any(action is a for a in view.legal_actions)
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            break
    assert result.terminated and not result.truncated and result.winner is not None
    assert 0 < driver.focal_offers_accepted <= driver.focal_offers
