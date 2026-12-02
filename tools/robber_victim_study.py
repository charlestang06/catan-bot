"""Matched victim-only robber policy and exact first-change mechanism branches."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict, replace
from itertools import combinations
from pathlib import Path
from statistics import mean

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.race_action_effects import _key
from colonist_rl.race_ssl import _covers, _geometry_recipes
from colonist_rl.robber_victim import MARGIN, select_victim
from colonist_rl.simulator import corrected_game
from tools.joint_strategy_match import ChanceTape, _opponent, finish_game, new_match, play_setup
from tools.turn_win_study import _write

BOARDS = tuple(range(169196000, 169196012))
AUDIT_BOARDS = BOARDS[:8]
AUDIT_REPLICATES = 2
TABLES = ("heuristics", "mixed")
ARMS = ("raw", "victim")
ROOT = Path(__file__).resolve().parents[1]


class TraceTape(ChanceTape):
    def __init__(self, seed, driver):
        super().__init__(seed, driver)
        self.trace = []

    def step(self, driver, view, action):
        self.trace.append((view.context.version, view.player_id, action))
        return super().step(driver, view, action)


class VictimActor:
    def __init__(self, enabled, checkpoint):
        self.raw = GuardedStrategy("raw")
        self.enabled = enabled
        self.checkpoint = checkpoint
        self.counts = Counter()
        self.changes = []

    def act(self, view):
        baseline = self.raw.act(view)
        if baseline.kind != "MOVE_ROBBER":
            return baseline
        self.counts["robber_moves"] += 1
        decision = select_victim(view, baseline)
        if decision is None:
            return baseline
        self.counts["scorable_multi_victim"] += 1
        selected = decision.action
        if selected is baseline:
            return baseline
        self.counts["qualifies"] += 1
        if not self.enabled:
            return baseline
        if (
            selected.target != baseline.target
            or selected.partner is None
            or selected.partner == baseline.partner
        ):
            raise ValueError("override must change only the robber victim")
        if not self.changes and self.checkpoint is not None:
            self.checkpoint(view, baseline, selected)
        self.changes.append(
            {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "raw": asdict(baseline),
                "selected": asdict(selected),
                "public_scores": [asdict(score) for score in decision.scores],
            }
        )
        return selected


def _audit_branch(checkpoint, tape, root, action, seed):
    driver, stream = deepcopy(checkpoint), deepcopy(tape)
    stream.seed = seed
    roll_start = len(stream.rolls)
    focal = root.player_id
    next_turn = root.context.turn_number + len(root.players)
    scores = {p.player_id: p.victory_points for p in root.players if p.player_id != focal}
    leader = {seat for seat, score in scores.items() if score == max(scores.values())}
    raw = GuardedStrategy("raw")
    view = driver.view
    recipes = _geometry_recipes(view, focal)
    ready = any(_covers(view.hand, cost) for cost in recipes)
    initial_points = root.own_victory_points
    action = next(a for a in view.legal_actions if a == action)
    steal, funded, own_point, own_build, leader_point = None, False, False, False, False
    steps = 0
    while True:
        turn = view.context.turn_number
        result = stream.step(driver, view, action)
        steps += 1
        if result.truncated:
            raise ValueError("robber audit truncated")
        focal_view = driver.env.observe(focal)
        if steps == 1:
            event = next(e for e in reversed(focal_view.events) if e.kind == "STEAL")
            if event.sequence != root.context.version + 1 or event.recipient != action.partner:
                raise ValueError("audit requires the exact focal steal")
            steal = event.resource
            if steal is None:
                raise ValueError("the focal actor must observe its stolen card")
            funded = not ready and any(_covers(focal_view.hand, cost) for cost in recipes)
        own_point |= focal_view.own_victory_points > initial_points
        own_build |= view.player_id == focal and action.kind in ("BUILD_CITY", "BUILD_SETTLEMENT")
        if turn < next_turn:
            leader_point |= any(
                p.player_id in leader and p.victory_points > scores[p.player_id]
                for p in focal_view.players
            )
        if result.terminated or focal_view.context.turn_number > next_turn:
            return {
                "stolen_resource": steal,
                "newly_funded_point_build": funded,
                "own_point": own_point,
                "own_city_or_settlement": own_build,
                "leader_point_before_next": leader_point,
                "leader_win_before_next": turn < next_turn and result.winner in leader,
                "winner": result.winner,
                "rolls": stream.rolls[roll_start:],
            }
        view = driver.view
        action = raw.act(view) if view.player_id == focal else _opponent(driver, view)


def _audit(captured, seed):
    driver, tape, view, baseline, selected = captured
    branches = []
    for replicate in range(AUDIT_REPLICATES):
        chance_seed = _key(seed, 389, view.context.version, replicate)
        raw, candidate = (
            _audit_branch(driver, tape, view, action, chance_seed)
            for action in (baseline, selected)
        )
        _check_rolls(raw, candidate)
        branches.append({"seed": chance_seed, "raw": raw, "victim": candidate})
    return {
        "root": observation_to_dict(replace(view, bank=None)),
        "raw": asdict(baseline),
        "selected": asdict(selected),
        "branches": branches,
    }


def _check_rolls(raw, candidate):
    if any(a != b for a, b in zip(raw["rolls"], candidate["rolls"])):
        raise ValueError("shared roll prefix diverged")


def _game(board, seat, table, arm, seed, audit):
    driver = new_match(board, seat, table)
    _, setup = play_setup(driver, "raw")
    tape = TraceTape(seed, driver)
    captured = None

    def capture(view, baseline, selected):
        nonlocal captured
        captured = deepcopy(driver), deepcopy(tape), view, baseline, selected

    actor = VictimActor(arm == "victim", capture if audit else None)
    result = finish_game(driver, actor, tape)
    return (
        {**result, "setup": setup, "counts": actor.counts, "changes": actor.changes},
        tape.trace,
        captured,
    )


def _board(board):
    rows = []
    claimed = set()
    for seat in range(4):
        seed = _key(board, 169196, seat)
        assignment = {}
        for table in TABLES:
            raw, raw_trace, _ = _game(board, seat, table, "raw", seed, False)
            candidate, changed_trace, saved = _game(
                board, seat, table, "victim", seed, board in AUDIT_BOARDS and table not in claimed
            )
            if raw["setup"] != candidate["setup"]:
                raise ValueError("policy arms used different setup")
            first = next((a for a, b in zip(raw_trace, changed_trace) if a != b), None)
            if candidate["changes"]:
                change = candidate["changes"][0]
                if first is None or first[:2] != (change["version"], seat):
                    raise ValueError("first divergence must be the recorded focal victim override")
                if asdict(first[2]) != change["raw"]:
                    raise ValueError("the changed root must have the same raw choice in both arms")
            elif raw_trace != changed_trace or raw["winner"] != candidate["winner"]:
                raise ValueError("a game without overrides must reproduce the exact trace")
            mechanism = None
            if saved is not None:
                mechanism = _audit(saved, seed)
                claimed.add(table)
            assignment[table] = {"raw": raw, "victim": candidate, "mechanism": mechanism}
        for a, b in combinations([v[arm] for v in assignment.values() for arm in ARMS], 2):
            _check_rolls(a, b)
        rows.append({"seat": seat, "chance_seed": seed, "tables": assignment})
    return {"board": board, "seats": rows}


def _contrast(values):
    draws = np.random.default_rng(169196).choice(values, size=(8_000, len(values))).mean(axis=1)
    return {
        "difference": mean(values),
        "board_bootstrap_95": np.quantile(draws, (0.025, 0.975)).tolist(),
        "board_deltas": values,
    }


def _mechanism_summary(cases):
    outcomes = [branch for case in cases for branch in case["branches"]]
    metrics = (
        "newly_funded_point_build",
        "own_city_or_settlement",
        "own_point",
        "leader_point_before_next",
        "leader_win_before_next",
    )
    return {
        "roots": len(cases),
        "paired_futures": len(outcomes),
        "different_stolen_resource": sum(
            o["raw"]["stolen_resource"] != o["victim"]["stolen_resource"] for o in outcomes
        ),
        "steals": {arm: Counter(o[arm]["stolen_resource"] for o in outcomes) for arm in ARMS},
        "outcomes": {
            metric: {
                "raw": sum(o["raw"][metric] for o in outcomes),
                "victim": sum(o["victim"][metric] for o in outcomes),
                "victim_only": sum(o["victim"][metric] and not o["raw"][metric] for o in outcomes),
                "raw_only": sum(o["raw"][metric] and not o["victim"][metric] for o in outcomes),
            }
            for metric in metrics
        },
    }


def summarize(packets):
    if tuple(packet["board"] for packet in packets) != BOARDS:
        raise ValueError("incomplete board panel")
    results = {}
    for table in TABLES:
        grouped = [[seat["tables"][table] for seat in p["seats"]] for p in packets]
        games = [game for board in grouped for game in board]
        case_groups = [
            [game["mechanism"] for game in board if game["mechanism"]] for board in grouped
        ]
        cases = [case for group in case_groups for case in group]
        flips = {"gained": [], "lost": []}
        for board, group in zip(BOARDS, grouped, strict=True):
            for seat, game in enumerate(group):
                if game["victim"]["won"] != game["raw"]["won"]:
                    flips["gained" if game["victim"]["won"] else "lost"].append([board, seat])
        results[table] = {
            "games_per_arm": len(games),
            "arms": {
                arm: {
                    "wins": sum(g[arm]["won"] for g in games),
                    "mean_final_vp": mean(g[arm]["focal_vp"] for g in games),
                    "counts": sum((Counter(g[arm]["counts"]) for g in games), Counter()),
                }
                for arm in ARMS
            },
            "overrides": sum(len(g["victim"]["changes"]) for g in games),
            "games_with_override": sum(bool(g["victim"]["changes"]) for g in games),
            "flips": flips,
            "contrast": {
                metric: _contrast(
                    [
                        mean(int(g["victim"][metric]) - int(g["raw"][metric]) for g in board)
                        for board in grouped
                    ]
                )
                for metric in ("won", "focal_vp")
            },
            "mechanism": {
                "boards": [board for board, cases in zip(BOARDS, case_groups) if cases],
                **_mechanism_summary(cases),
            },
        }
    return results


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _binding():
    paths = (
        *sorted((ROOT / "src/colonist_rl").rglob("*.py")),
        ROOT / "uv.lock",
        Path(__file__),
        *(
            ROOT / "tools" / name
            for name in (
                "joint_strategy_match.py",
                "turn_win_study.py",
                "catan_wave_mixed_study.py",
            )
        ),
    )
    return {str(p.relative_to(ROOT)): _digest(p) for p in paths}


def run(out, workers):
    source = _binding()
    out.mkdir(parents=True, exist_ok=False)
    _write(
        out / "protocol.json",
        {
            "boards": BOARDS,
            "seats": (0, 1, 2, 3),
            "tables": TABLES,
            "arms": ARMS,
            "workers": workers,
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "source_sha256": source,
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "no_domestic_offers": True,
            "placement": "raw",
            "continuation": "guarded raw",
            "victim_margin": MARGIN,
            "audit_boards": AUDIT_BOARDS,
            "audit_replicates": AUDIT_REPLICATES,
            "audit_sampling": "first changed root in first occupied seat per table on scheduled board",
        },
    )
    packets, receipts = [], {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for packet in pool.map(_board, BOARDS):
            path = out / f"{packet['board']}.json"
            _write(path, packet)
            receipts[path.name] = _digest(path)
            packets.append(packet)
            print(f"{len(packets)}/{len(BOARDS)} boards complete", flush=True)
    if _binding() != source:
        raise ValueError("sources changed during victim evaluation")
    _write(out / "result.json", {"tables": summarize(packets), "packet_sha256": receipts})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/short-pivot-wave/robber"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
