"""Replay the same controlled turn with frozen and finish-protected price selectors."""

import gzip
import json
from dataclasses import asdict, replace
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.incoming_trade_risk import (
    IncomingTradeRiskPolicy,
    affordable_build_points,
    hand_after_trade,
    point_build_options,
)
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.goal_trade import GoalTradePlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.planner.priced_trade import (
    propose_priced_trade,
    recipes,
    recipient_incentive,
)
from colonist_rl.planner.turn_win_search import search_turn_win
from tools.joint_strategy_match import ChanceTape, new_match
from tools.public_fact_replay import set_synthetic_hands

DIRECTORY = Path(__file__).resolve().parents[1] / "docs/experiments/finish-protected-pricing"


def restore():
    """Replay the saved journal prefix including offers and its original chance tape."""
    with gzip.open(DIRECTORY / "witness-prefix.json.gz", "rt") as stream:
        data = json.load(stream)
    driver = new_match(data["board"], data["seat"], "heuristics")
    tape = ChanceTape(data["chance"], driver, reuse_observations=True)
    events = {item["version"]: item["trade"] for item in data["events"]}
    for version, player, raw in data["trace"]:
        view = driver.view
        if trade := events.get(view.context.version):
            driver.env.offer_trade(
                replace(TradeOffer(**trade), offer_id=f"match-{view.context.version}")
            )
            driver.env.observe(data["seat"])
            view = driver.view
        assert (version, player) == (view.context.version, view.player_id)
        original = next(a for a in view.legal_actions if a == Action(**raw))
        tape.step(driver, view, original)
    assert driver.view.context.version == data["version"]

    # Controlled private hands are installed only by this replay, outside all policy calls.
    set_synthetic_hands(driver.env, data["controlled_hands"])
    driver.env._observations.clear()
    for log in driver.env._events:
        log.clear()
    assert observation_to_dict(driver.view) == json.loads(
        (DIRECTORY / "winning-root.json").read_text()
    )
    return driver, tape


def _summarize(action):
    return {k: v for k, v in asdict(action).items() if v is not None and v != (0,) * 5}


def _response(view, guarded):
    offer = view.context.offer
    options = point_build_options(view, view.player_id)
    after = hand_after_trade(view.hand, offer.receive, offer.give)
    own = next(p for p in view.players if p.player_id == view.player_id)
    utility = recipient_incentive(
        view.hand,
        after,
        recipes(view, own, options),
        affordable_build_points(view.hand, options),
        affordable_build_points(after, options),
    )
    if guarded:
        selected = IncomingTradeRiskPolicy(response="risk").respond(
            view, HeuristicPolicy(0).act(view)
        )
    else:
        kind = "ACCEPT_TRADE" if utility > 1e-9 else "REJECT_TRADE"
        selected = next(a for a in view.legal_actions if a.kind == kind)
    assert any(selected is a for a in view.legal_actions)
    return selected, utility


def branch(arm):
    driver, tape = restore()
    root = driver.view
    assert root.own_victory_points == 8 and immediate_win_action(root) is None
    assert GoalTradePlannerPolicy().propose(root) is None
    expected_root = search_turn_win(root).proof
    assert expected_root is not None
    planner = PlannerPolicy()
    offer = planner.propose(root) if arm == "protected" else propose_priced_trade(root)
    response = incentive = None
    if arm == "protected":
        assert offer is None
    else:
        assert offer == TradeOffer("priced-2-263", 2, 1, (0, 1, 0, 1, 0), (0, 0, 0, 0, 1))
        if arm != "skip":
            driver.env.offer_trade(offer)
            view = driver.view
            selected, incentive = _response(view, guarded=arm == "guarded")
            response = selected.kind
            tape.step(driver, view, selected)

    proof_after_response = search_turn_win(driver.view).proof
    actions = []
    while (view := driver.view).player_id == root.player_id:
        chosen = planner.act(view)
        assert any(chosen is a for a in view.legal_actions)
        result = tape.step(driver, view, chosen)
        actions.append(_summarize(chosen))
        if result.terminated or chosen.kind == "END_TURN":
            break
    if arm == "incentive":
        assert response == "ACCEPT_TRADE" and proof_after_response is None
        assert not result.terminated and result.winner is None
        assert driver.env.observe(root.player_id).own_victory_points == 9
        assert actions == [{"kind": "BUILD_CITY", "target": 52}, {"kind": "END_TURN"}]
    else:
        if arm == "guarded":
            assert response == "REJECT_TRADE"
        assert result.terminated and result.winner == root.player_id
        assert driver.env.observe(root.player_id).own_victory_points == 10
        assert actions == [_summarize(a) for a in expected_root.route]
    return {
        "proposed": asdict(offer) if offer else None,
        "submitted": offer is not None and arm != "skip",
        "response": response,
        "recipient_incentive": incentive,
        "proof_after_response": (
            [_summarize(a) for a in proof_after_response.route] if proof_after_response else None
        ),
        "executed": actions,
        "points_at_turn_end": driver.env.observe(root.player_id).own_victory_points,
        "winner_at_turn_end": result.winner,
    }


def run():
    return {
        "source_commit": "de45b376",
        "source_journal": "docs/experiments/trade-price-hard/games.jsonl.gz",
        "source_journal_sha256": "0e41bf5e74bea3c76940a1c87f2a64e9fe1851f6d60d07195998855588a4bbca",
        "source_witness": "docs/experiments/trade-price-promotion/certain-win-counterexample.json",
        "board": 198724100,
        "seat": 2,
        "version": 263,
        "construction": "Archived board and action prefix with four controlled hands and reconciled bank and beliefs.",
        "engine": verify_engine_installation(),
        "branches": {arm: branch(arm) for arm in ("skip", "guarded", "incentive", "protected")},
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
