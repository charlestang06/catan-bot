"""Matched destination-road games and exact-root paired follow-through audits."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import monotonic

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.contracts import Action
from colonist_rl.destination_roads import DestinationRoadPolicy, destination_evaluator
from colonist_rl.immediate_turn_win import immediate_win_action
from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.public_turn_planner import (
    TurnPlannerConfig,
    _Geometry,
    _initial_projection,
    _root_transition,
    _transition,
    _Work,
    plan_turn,
)
from colonist_rl.settlement_sites import settlement_exclusion
from tools.joint_strategy_match import ChanceTape, _opponent, finish_game, new_match, play_setup
from tools.race_teacher_study import _interval, _sha, _source, _write

BOARDS = tuple(range(169199000, 169199012))
PERSISTENCE_BOARDS = tuple(range(169199100, 169199112))
PROBE = (169199099,)
ARMS = ("raw", "destination")
_PLANNER = TurnPlannerConfig()


def _snapshot(view):
    return _sha(observation_to_dict(view))


def _projected(view, plan):
    """Rebuild the winning beam prefix using the same public transition contracts."""
    root = _initial_projection(view)
    geometry = _Geometry(view, _Work(_PLANNER))
    state = _root_transition(view, root, plan.first_action, geometry.describe(root))
    if state is None:
        return root, None, None
    first = state
    for step in plan.steps[1:]:
        state = _transition(view, state, step, geometry.describe(state))
        if state is None:
            raise ValueError("selected plan contains an infeasible projected suffix")
    return root, first, state


class _Actor:
    def __init__(self, *, destination=False):
        self.destination = destination
        self.changes = []
        self.commitments = []
        self.open_targets = {}
        self.focal_decisions = 0
        self.eligible = 0
        self.scored = 0
        self.guards = 0
        self.paid_roads = 0
        self.free_roads = 0
        self.maritime_cards = 0
        self.sites_built = {}
        self.anchor = None

    def _observe(self, view):
        if not self.open_targets:
            return
        blocked = settlement_exclusion(view.board, view.buildings)
        for site, row in tuple(self.open_targets.items()):
            wait = (view.context.turn_number - row["turn"]) // 4
            if site in blocked:
                row.update(status="blocked", elapsed_own_turns=wait)
            elif wait > 4:
                row.update(status="expired", elapsed_own_turns=wait)
            else:
                continue
            self.open_targets.pop(site)

    def _track(self, view, action):
        if action.kind == "BUILD_ROAD":
            if view.context.free_roads:
                self.free_roads += 1
            else:
                self.paid_roads += 1
                for row in self.open_targets.values():
                    if action.target in row["route"]:
                        row["paid_route_edges"] += 1
        elif action.kind == "MARITIME_TRADE":
            self.maritime_cards += sum(action.give)
        elif action.kind == "BUILD_SETTLEMENT":
            self.sites_built[action.target] = view.context.turn_number
            goal = self.open_targets.pop(action.target, None)
            if goal is not None:
                age = (view.context.turn_number - goal["turn"]) // 4
                goal.update(status="settled", elapsed_own_turns=age)

    def _record_change(self, view, evaluator, raw, planned):
        initial, first, final = _projected(view, planned)
        intent = evaluator.best_intent(final) if final is not None else None
        start = evaluator.best_intent(initial, vertex=intent.vertex) if intent else None
        after = evaluator.best_intent(first, vertex=intent.vertex) if intent and first else None
        advancing = bool(
            planned.first_action.kind == "BUILD_ROAD"
            and start
            and after
            and len(after.remaining_edges) < len(start.remaining_edges)
        )
        row = {
            "version": view.context.version,
            "turn": view.context.turn_number,
            "view_sha256": _snapshot(view),
            "raw": asdict(raw.first_action),
            "destination": asdict(planned.first_action),
            "planned_steps": [asdict(step) for step in planned.steps],
            "intent": asdict(intent) if intent else None,
            "before": asdict(start) if start else None,
            "after_root": asdict(after) if after else None,
            "advancing": advancing,
        }
        self.changes.append(row)
        if advancing and start.vertex not in self.open_targets:
            tracked = {
                "vertex": start.vertex,
                "version": view.context.version,
                "turn": view.context.turn_number,
                "route": after.route,
                "paid_route_edges": 0,
                "status": "open",
            }
            self.open_targets[start.vertex] = tracked
            self.commitments.append(tracked)

    def act(self, view):
        self._observe(view)
        self.focal_decisions += 1
        action = view.legal_actions[0] if len(view.legal_actions) == 1 else None
        if action is None:
            action = immediate_win_action(view)
            self.guards += int(action is not None)
        if action is None:
            evaluator = destination_evaluator(view) if self.destination else None
            raw = plan_turn(view)
            if evaluator is None:
                action = raw.first_action
            else:
                self.eligible += 1
                planned = plan_turn(view, evaluator=evaluator)
                self.scored += int(planned.evaluator_calls > 0)
                action = planned.first_action
                if action is not raw.first_action:
                    self._record_change(view, evaluator, raw, planned)
                elif self.anchor is None and planned.evaluator_calls:
                    self.anchor = {
                        "version": view.context.version,
                        "turn": view.context.turn_number,
                        "view_sha256": _snapshot(view),
                        "raw": asdict(action),
                        "destination": asdict(action),
                        "advancing": False,
                    }
        if not any(action is member for member in view.legal_actions):
            raise ValueError("focal action left the original menu")
        self._track(view, action)
        return action

    def finalize(self, view):
        self._observe(view)
        for row in self.open_targets.values():
            row.update(
                status="game_ended", elapsed_own_turns=(view.context.turn_number - row["turn"]) // 4
            )
        return {
            "focal_decisions": self.focal_decisions,
            "guard_actions": self.guards,
            "eligible_decisions": self.eligible,
            "scored_decisions": self.scored,
            "paid_roads": self.paid_roads,
            "free_roads": self.free_roads,
            "maritime_cards_given": self.maritime_cards,
            "sites_built": self.sites_built,
            "changes": self.changes,
            "commitments": self.commitments,
            "same_action_anchor": self.anchor,
        }


def _seed(board, seat):
    return board * 10 + seat


def _table(board):
    return "heuristics" if (board - BOARDS[0]) % 2 == 0 else "mixed"


def _start(board, seat):
    driver = new_match(board, seat, table=_table(board))
    opening, journal = play_setup(driver, "raw")
    return driver, _snapshot(opening), journal


def _same_rolls(first, other):
    bound = min(len(first), len(other))
    if not bound or first[:bound] != other[:bound]:
        raise ValueError("paired games disagree on their common dice prefix")
    return bound


def _game(board, seat):
    driver, opening, journal = _start(board, seat)
    rows = {}
    for arm in ARMS:
        replay = deepcopy(driver)
        if _snapshot(replay.env.observe(seat)) != opening:
            raise ValueError("copied match starts at a different public setup")
        actor = _Actor(destination=arm == "destination")
        result = finish_game(replay, actor, ChanceTape(_seed(board, seat), replay))
        rows[arm] = {**result, **actor.finalize(replay.env.observe(seat))}
        if result["won"] != (result["winner"] == seat):
            raise ValueError("terminal win label disagrees with winner")
    checks = _same_rolls(*(rows[arm]["rolls"] for arm in ARMS))
    return {
        "board": board,
        "seat": seat,
        "table": _table(board),
        "chance": _seed(board, seat),
        "opening_sha256": opening,
        "setup": journal,
        "roll_checks": checks,
        "arms": rows,
    }


def _board(job):
    board, out = job
    cases = [_game(board, seat) for seat in range(4)]
    _write(Path(out) / f"board-{board}.json", cases)
    return cases


def _metrics(cases):
    data = {}
    for arm in ARMS:
        games = [row["arms"][arm] for row in cases]
        data[arm] = {
            "wins": sum(game["won"] for game in games),
            "mean_final_vp": mean(game["focal_vp"] for game in games),
            "paid_roads": sum(game["paid_roads"] for game in games),
            "free_roads": sum(game["free_roads"] for game in games),
            "maritime_cards_given": sum(game["maritime_cards_given"] for game in games),
            "settlements": sum(len(game["sites_built"]) for game in games),
            "cities": sum(game["focal_actions"].get("BUILD_CITY", 0) for game in games),
            "focal_decisions": sum(game["focal_decisions"] for game in games),
            "scored_decisions": sum(game["scored_decisions"] for game in games),
            "eligible_decisions": sum(game["eligible_decisions"] for game in games),
            "guard_actions": sum(game["guard_actions"] for game in games),
            "first_city_turns": [game["first_city_turn"] for game in games],
            "first_settlement_turns": [game["first_settlement_turn"] for game in games],
        }
    return data


def _paired(cases):
    boards = sorted({r["board"] for r in cases})
    wins, vp, gained, lost = [], [], 0, 0
    for board in boards:
        pairs = [row["arms"] for row in cases if row["board"] == board]
        win = [g["destination"]["won"] - g["raw"]["won"] for g in pairs]
        wins.append(sum(win))
        gained += win.count(1)
        lost += win.count(-1)
        vp.append(mean(g["destination"]["focal_vp"] - g["raw"]["focal_vp"] for g in pairs))
    rng = np.random.default_rng(169199000)
    boot = rng.choice(vp, (10_000, len(vp))).mean(axis=1)
    return {
        "extra_wins": sum(wins),
        "win_rate_difference": sum(wins) / len(cases),
        "win_interval": _interval(wins),
        "wins_gained": gained,
        "wins_lost": lost,
        "mean_final_vp_difference": mean(vp),
        "vp_interval": np.quantile(boot, (0.025, 0.975)).tolist(),
    }


def _persistence_gate(win, interval, commits, commitment_games, converted):
    return (
        commits >= 8
        and commitment_games >= 6
        and 2 * converted >= commits
        and win >= 4
        and interval[0] > 0
    )


def _summarize(cases):
    data = _metrics(cases)
    changes = [change for row in cases for change in row["arms"]["destination"]["changes"]]
    commitments = [c for row in cases for c in row["arms"]["destination"]["commitments"]]
    commitment_games = sum(bool(row["arms"]["destination"]["commitments"]) for row in cases)
    settled = [c for c in commitments if c["status"] == "settled"]
    paired = _paired(cases)
    gate = _persistence_gate(
        paired["extra_wins"],
        paired["win_interval"],
        len(commitments),
        commitment_games,
        len(settled),
    )
    return {
        "cases": len(cases),
        "arms": data,
        "paired": paired,
        "by_table": {
            table: _metrics([r for r in cases if r["table"] == table])
            for table in ("heuristics", "mixed")
            if any(r["table"] == table for r in cases)
        },
        "changed": len(changes),
        "changed_games": sum(bool(row["arms"]["destination"]["changes"]) for row in cases),
        "changed_pairs": [
            {"raw": raw, "destination": dest, "count": count}
            for (raw, dest), count in sorted(
                Counter((c["raw"]["kind"], c["destination"]["kind"]) for c in changes).items()
            )
        ],
        "advancing_road_changes": sum(change["advancing"] for change in changes),
        "commits": len(commitments),
        "commitment_games": commitment_games,
        "target_status": dict(Counter(c["status"] for c in commitments)),
        "converted_elapsed_own_turns": [c["elapsed_own_turns"] for c in settled],
        "persistence_gate_passed": gate,
        "roll_checks": sum(row["roll_checks"] for row in cases),
    }


def _audit(case, change):
    board, seat, version = case["board"], case["seat"], change["version"]
    driver, opening, journal = _start(board, seat)
    if opening != case["opening_sha256"] or _sha(journal) != _sha(case["setup"]):
        raise ValueError("audit setup failed exact reproduction")
    tape = ChanceTape(case["chance"], driver)
    actor = DestinationRoadPolicy()
    while driver.env.version < version:
        view = driver.view
        action = actor.act(view) if view.player_id == seat else _opponent(driver, view)
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            raise ValueError("decision audit reached an early game end")
    view = driver.view
    if _snapshot(view) != change["view_sha256"] or view.player_id != seat:
        raise ValueError("archived changed menu failed exact reproduction")
    if actor.act(view) != Action(**change["destination"]) or GuardedStrategy("raw").act(
        view
    ) != Action(**change["raw"]):
        raise ValueError("changed action values failed exact reproduction")
    outcomes = {}
    for arm in ARMS:
        branch, chance = deepcopy(driver), deepcopy(tape)
        root = branch.view
        first = next(a for a in root.legal_actions if a == Action(**change[arm]))
        result = chance.step(branch, root, first)
        if result.terminated or result.truncated:
            raise ValueError("changed action unexpectedly ended the game immediately")
        raw = _Actor()
        final = finish_game(branch, raw, chance)
        outcomes[arm] = {**final, **raw.finalize(branch.env.observe(seat))}
    _same_rolls(*(outcomes[arm]["rolls"] for arm in ARMS))
    return {
        "board": board,
        "seat": seat,
        "table": case["table"],
        "root": observation_to_dict(view),
        "decision": change,
        "equal_follow_on": "guarded raw",
        "outcomes": outcomes,
    }


def _decision_audits(cases):
    candidates = []
    for row in cases:
        arm = row["arms"]["destination"]
        for change in arm["changes"]:
            status = next(
                (c["status"] for c in arm["commitments"] if c["version"] == change["version"]),
                None,
            )
            ranking = 0 if status == "settled" else 1 if change["advancing"] else 2
            candidates.append((ranking, row["board"], row["seat"], change["version"], row, change))
        if arm["same_action_anchor"] is not None:
            anchor = arm["same_action_anchor"]
            candidates.append((3, row["board"], row["seat"], anchor["version"], row, anchor))
    examples = []
    for *_key, case, choice in sorted(candidates, key=lambda row: row[:4]):
        if all(ex["board"] != case["board"] for ex in examples):
            examples.append(_audit(case, choice))
        if len(examples) == 2:
            return examples
    return examples


def _binding():
    paths = (Path(__file__), Path(__file__).with_name("joint_strategy_match.py"))
    return {
        "project": _source(),
        "runners": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    }


def run(out, workers, *, probe=False):
    boards = PROBE if probe else BOARDS
    if set(BOARDS) & set(PERSISTENCE_BOARDS) or set(PROBE) & (
        set(BOARDS) | set(PERSISTENCE_BOARDS)
    ):
        raise ValueError("road experiment board ranges must be disjoint")
    started = monotonic()
    out.mkdir(parents=True, exist_ok=False)
    packets = out / "boards"
    packets.mkdir()
    binding = _binding()
    _write(
        out / "intent.json",
        {
            "boards": boards,
            "seats": (0, 1, 2, 3),
            "raw_setup": True,
            "guarded_raw_reference": True,
            "corrected_topology": True,
            "no_domestic_offers": True,
            "lineups": {board: _table(board) for board in boards},
            "source_binding": binding,
            "persistence_boards": PERSISTENCE_BOARDS,
            "persistence_gate": {
                "commitments": 8,
                "commitment_games": 6,
                "conversion_within_four_own_turns": 0.5,
                "extra_wins": 4,
                "positive_board_interval_lower": True,
            },
        },
    )
    cases = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for rows in pool.map(_board, [(b, str(packets)) for b in boards]):
            cases.extend(rows)
            print(f"{rows[0]['board']} closed {len(rows) * len(ARMS)} games", flush=True)
    if {(r["board"], r["seat"]) for r in cases} != {(b, s) for b in boards for s in range(4)}:
        raise ValueError("incomplete paired board panel")
    if binding != _binding():
        raise ValueError("source changed during the experiment")
    summary = _summarize(cases)
    _write(out / "result.json", {**summary, "elapsed_seconds": monotonic() - started})
    if not probe:
        _write(out / "decision-audits.json", _decision_audits(cases))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, probe=args.probe)


if __name__ == "__main__":
    main()
