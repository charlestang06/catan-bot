"""Real corrected matches with separately coupled rolls, steals, and development draws."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from dataclasses import asdict

from colonist_rl.joint_strategy import first_placement
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.catan_wave_mixed_study import MIXED_ORDERS, PortfolioOpponent
from tools.opening_opponent_pool import DraftOpponent
from tools.turn_win_study import _action, _driver, _step

SETUP_PROMPTS = frozenset(("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"))


DEFAULT_TABLE = "hybrid"
DRAFT_LINEUPS = {
    "hybrid": ("heuristic", "ore_wheat_sheep", "port"),
    "specialists": ("ore_wheat_sheep", "wood_brick", "port"),
}
OPPONENT_TABLES = (DEFAULT_TABLE, "mixed", "heuristics", "specialists")


def new_match(board, seat, table=DEFAULT_TABLE):
    driver = _driver(board, seat)
    if table == "mixed":
        order = MIXED_ORDERS[(4 * board + seat) % len(MIXED_ORDERS)]
        for offset, role in enumerate(order, start=1):
            if role != "heuristic":
                driver.policies[(seat + offset) % 4] = PortfolioOpponent(role)
    elif table in DRAFT_LINEUPS:
        roles = DRAFT_LINEUPS[table]
        shift = (board + seat) % len(roles)
        for offset, role in enumerate(roles[shift:] + roles[:shift], start=1):
            if role != "heuristic":
                driver.policies[(seat + offset) % 4] = DraftOpponent(role)
    elif table != "heuristics":
        raise ValueError(f"unknown table {table}")
    return driver


def _opponent(driver, view):
    return _action(view, driver.policies[view.player_id].act(view))


def play_setup(driver, placement="raw", *, on_focal=None):
    """Complete snake setup, then return the focal player's public view and exact log."""
    raw = PublicTurnPlannerPolicy()
    journal = []
    while (view := driver.view).context.kind in SETUP_PROMPTS:
        incumbent = None
        if view.player_id == driver.learner:
            incumbent = raw.act(view)
            action = (
                first_placement(view, incumbent, placement)
                if isinstance(placement, str)
                else placement(view, incumbent)
            )
            _action(view, action)
            if on_focal is not None:
                on_focal(view, incumbent, action)
        else:
            action = _opponent(driver, view)
        journal.append(
            {
                "actor": view.player_id,
                "version": view.context.version,
                "prompt": view.context.kind,
                "action": asdict(action),
                "incumbent": asdict(incumbent) if incumbent is not None else None,
            }
        )
        result = _step(driver, action)
        if result.terminated or result.truncated:
            raise ValueError("match ended during setup")
    focal = driver.env.observe(driver.learner)
    if len(journal) != 16 or len(focal.buildings) != 8 or len(focal.roads) != 8:
        raise ValueError("need a newly completed four-player snake setup")
    return focal, tuple(journal)


class ChanceTape:
    """Isolate simulation randomness by public turn, independent of action counts."""

    def __init__(self, seed, driver, *, reuse_observations=False):
        self.seed = seed
        self.reuse_observations = reuse_observations
        self.rolls = []
        self.steals = Counter()
        # The engine uses the end of this deck for the next draw. Only the study
        # touches its order. Held cards and the public history stay unchanged.
        deck = driver.env.game.state.development_listdeck
        deck.sort()
        random.Random(_key(seed, 2)).shuffle(deck)

    def step(self, driver, view, action):
        turn = view.context.turn_number
        if action.kind == "ROLL":
            driver.env._rng_state = random.Random(_key(self.seed, 0, turn)).getstate()
        elif action.kind == "MOVE_ROBBER" and action.partner is not None:
            index = self.steals[turn]
            self.steals[turn] += 1
            driver.env._rng_state = random.Random(_key(self.seed, 1, turn, index)).getstate()
        if self.reuse_observations:
            result = driver.step(action)
            # Keep the focal ledger reconciled at every version.
            if result.observation.player_id != driver.learner:
                driver.env.observe(driver.learner)
        else:
            result = _step(driver, action)
        if action.kind == "ROLL":
            total = next(
                event.count
                for event in reversed(result.observation.events)
                if event.kind == "DICE_ROLL"
            )
            self.rolls.append((turn, total))
        return result


def finish_game(driver, actor, tape, *, on_focal=None):
    """Continue the exact setup or midgame snapshot until the simulator has a winner."""
    result = None
    trace = hashlib.sha256()
    focal_actions = Counter()
    first_city = first_settlement = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        if view.player_id == driver.learner:
            action = _action(view, actor.act(view))
            if on_focal is not None:
                on_focal(view, action)
            focal_actions[action.kind] += 1
            if first_city is None and action.kind == "BUILD_CITY":
                first_city = view.context.turn_number
            if first_settlement is None and action.kind == "BUILD_SETTLEMENT":
                first_settlement = view.context.turn_number
        else:
            action = _opponent(driver, view)
        trace.update(json.dumps((view.player_id, asdict(action)), sort_keys=True).encode())
        result = tape.step(driver, view, action)
    if not result.terminated or result.truncated or result.winner is None or driver.offers:
        raise ValueError("need a resolved game with no domestic offers")
    final = driver.env.observe(driver.learner)
    own = next(p for p in final.players if p.player_id == driver.learner)
    return {
        "winner": result.winner,
        "won": result.winner == driver.learner,
        "focal_vp": final.own_victory_points,
        "steps": driver.env.version,
        "rolls": tuple(tape.rolls),
        "trace_sha256": trace.hexdigest(),
        "focal_actions": dict(focal_actions),
        "first_city_turn": first_city,
        "first_settlement_turn": first_settlement,
        "final_longest_road": own.has_longest_road,
        "final_largest_army": own.has_largest_army,
    }
