"""Matched Largest Army defense games and bounded first-change mechanism replays."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.army_award_defense import KNIGHT, army_threats, choose_army_defense
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.race_action_effects import _key
from colonist_rl.simulator import corrected_game
from tools.joint_strategy_match import _opponent, finish_game, new_match, play_setup
from tools.race_teacher_study import _interval
from tools.robber_victim_study import TraceTape, _check_rolls
from tools.turn_win_study import _action, _write

BOARDS = tuple(range(169201000, 169201012))
ARMS = ("ordinary", "defense")
REPLICATES = 2
ROOT = Path(__file__).resolve().parents[1]


class DefenseActor:
    def __init__(self, enabled, capture):
        self.parent = GuardedStrategy("knight_city")
        self.enabled = enabled
        self.capture = capture
        self.counts = Counter()
        self.changes = []

    def act(self, view):
        baseline = self.parent.act(view)
        threats = army_threats(view)
        if threats is None:
            return baseline
        self.counts["army_decisions"] += 1
        self.counts["possible_overtake"] += bool(threats)
        self.counts["possible_winning_overtake"] += any(t.could_win for t in threats)
        selected = choose_army_defense(view, baseline, self.parent.act)
        if selected is None:
            return baseline
        self.counts[selected.reason] += 1
        if not self.enabled:
            return baseline
        if self.capture is not None and not self.changes:
            self.capture(view, baseline, selected.action)
        self.changes.append(
            {
                "turn": view.context.turn_number,
                "version": view.context.version,
                "ordinary": asdict(baseline),
                "defense": asdict(selected.action),
                "reason": selected.reason,
                "threats": [asdict(t) for t in selected.threats],
            }
        )
        return selected.action


def _game(board, seat, table, arm, seed, audit):
    driver = new_match(board, seat, table)
    _, setup = play_setup(driver, "raw")
    tape = TraceTape(seed, driver)
    checkpoint = None

    def capture(view, baseline, selected):
        nonlocal checkpoint
        checkpoint = (deepcopy(driver), deepcopy(tape), view, baseline, selected)

    actor = DefenseActor(arm == "defense", capture if audit else None)
    result = finish_game(driver, actor, tape)
    return (
        {**result, "setup": setup, "counts": actor.counts, "changes": actor.changes},
        tape.trace,
        checkpoint,
    )


def _branch(checkpoint, tape, root, first, seed, *, defend):
    driver, stream = deepcopy(checkpoint), deepcopy(tape)
    stream.seed = seed
    dice_start = len(stream.rolls)
    focal = root.player_id
    next_turn = root.context.turn_number + len(root.players)
    initial_vp = root.own_victory_points
    parent = GuardedStrategy("knight_city")
    view = driver.view
    action = next(a for a in view.legal_actions if a == first)
    spend = Counter()
    retained, early_swing, point = True, False, False
    early_knights = None
    while True:
        turn = view.context.turn_number
        if view.player_id == focal:
            spend["knights_played"] += action.kind == KNIGHT
            spend["dev_buys"] += action.kind == "BUY_DEVELOPMENT_CARD"
            if action.kind == "BUY_DEVELOPMENT_CARD":
                spend["dev_cards_spent"] += sum(PUBLIC_BUILD_COSTS[action.kind])
            elif action.kind in ("BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD"):
                if not view.context.free_roads:
                    spend["build_cards_spent"] += sum(PUBLIC_BUILD_COSTS[action.kind])
            elif action.kind == "MARITIME_TRADE":
                spend["trade_cards_spent"] += sum(action.give) - sum(action.receive)
        result = stream.step(driver, view, action)
        if result.truncated:
            raise ValueError("army audit truncated")
        focal_view = driver.env.observe(focal)
        own = next(p for p in focal_view.players if p.player_id == focal)
        if turn < next_turn:
            retained &= own.has_largest_army
            early_swing |= (
                action.kind == KNIGHT
                and result.winner is not None
                and result.winner != focal
                and any(
                    p.player_id == result.winner and not p.has_largest_army for p in view.players
                )
                and any(
                    p.player_id == result.winner and p.has_largest_army for p in focal_view.players
                )
            )
            if focal_view.context.turn_number >= next_turn:
                early_knights = focal_view.development[0]
        point |= focal_view.own_victory_points > initial_vp
        if result.terminated or focal_view.context.turn_number > next_turn:
            return {
                "held_to_next_turn_or_terminal": retained,
                "rival_won_by_army_before_next": early_swing,
                "own_point_by_next_turn_end": point,
                "own_vp_delta": focal_view.own_victory_points - initial_vp,
                "held_knights_at_next_turn": early_knights,
                "winner": result.winner,
                "spend": spend,
                "rolls": stream.rolls[dice_start:],
            }
        view = driver.view
        action = parent.act(view) if view.player_id == focal else _opponent(driver, view)
        if (
            defend
            and view.player_id == focal
            and view.context.turn_number == root.context.turn_number
        ):
            selected = choose_army_defense(view, action, parent.act)
            if selected is not None:
                action = selected.action
        _action(view, action)


def _audit(saved, seed):
    driver, tape, root, baseline, selected = saved
    branches = []
    for rep in range(REPLICATES):
        future = _key(seed, 789, root.context.version, rep)
        ordinary = _branch(driver, tape, root, baseline, future, defend=False)
        defense = _branch(driver, tape, root, selected, future, defend=True)
        _check_rolls(ordinary, defense)
        branches.append({"ordinary": ordinary, "defense": defense, "seed": future})
    return {"root": observation_to_dict(replace(root, bank=None)), "futures": branches}


def _board(board):
    table = "heuristics" if board % 2 == 0 else "mixed"
    sampled = False
    seats = []
    for seat in range(4):
        seed = _key(board, 169201, seat)
        ordinary, raw_trace, _ = _game(board, seat, table, "ordinary", seed, False)
        defense, trace, saved = _game(board, seat, table, "defense", seed, not sampled)
        _check_rolls(ordinary, defense)
        if ordinary["setup"] != defense["setup"]:
            raise ValueError("both arms must share setup")
        first = next(((a, b) for a, b in zip(raw_trace, trace) if a != b), None)
        if defense["changes"]:
            change = defense["changes"][0]
            if first is None or any(a[:2] != (change["version"], seat) for a in first):
                raise ValueError("effect must start at the exact first logged deviation")
            if [asdict(a[2]) for a in first] != [change[arm] for arm in ARMS]:
                raise ValueError("recorded action is not the one used")
        elif raw_trace != trace or ordinary["winner"] != defense["winner"]:
            raise ValueError("same actions must give the same game")
        audit = _audit(saved, seed) if saved is not None else None
        sampled |= audit is not None
        seats.append(
            {
                "seat": seat,
                "chance_seed": seed,
                "ordinary": ordinary,
                "defense": defense,
                "audit": audit,
            }
        )
    return {"board": board, "table": table, "seats": seats}


def _mechanism(roots):
    rows = [case for root in roots for case in root["futures"]]
    if not rows:
        return {"roots": 0, "paired_futures": 0}
    return {
        "roots": len(roots),
        "paired_futures": len(rows),
        "metrics": {
            key: {arm: sum(row[arm][key] for row in rows) for arm in ARMS}
            for key in (
                "held_to_next_turn_or_terminal",
                "rival_won_by_army_before_next",
                "own_point_by_next_turn_end",
                "own_vp_delta",
            )
        },
        "spend": {arm: sum((Counter(r[arm]["spend"]) for r in rows), Counter()) for arm in ARMS},
        "knights_at_next_horizon": {
            "paired_observed": sum(
                all(r[arm]["held_knights_at_next_turn"] is not None for arm in ARMS) for r in rows
            ),
            "paired_count_sum": {
                arm: sum(
                    r[arm]["held_knights_at_next_turn"]
                    for r in rows
                    if all(r[a]["held_knights_at_next_turn"] is not None for a in ARMS)
                )
                for arm in ARMS
            },
        },
    }


def summarize(packets):
    if tuple(p["board"] for p in packets) != BOARDS:
        raise ValueError("expected the complete frozen board panel")
    result = {}
    for group in ("all", "heuristics", "mixed"):
        boards = [p for p in packets if group in ("all", p["table"])]
        seats = [g for p in boards for g in p["seats"]]
        arms = {}
        for arm in ARMS:
            games = [g[arm] for g in seats]
            arms[arm] = {
                "wins": sum(g["won"] for g in games),
                "mean_final_vp": mean(g["focal_vp"] for g in games),
                "final_army": sum(g["final_largest_army"] for g in games),
                "action_counts": sum((Counter(g["focal_actions"]) for g in games), Counter()),
                "policy_counts": sum((Counter(g["counts"]) for g in games), Counter()),
            }
        flips = {"gain": [], "loss": []}
        for p in boards:
            for g in p["seats"]:
                if g["ordinary"]["won"] != g["defense"]["won"]:
                    flips["gain" if g["defense"]["won"] else "loss"].append([p["board"], g["seat"]])
        contrasts = {}
        for metric in ("won", "focal_vp"):
            sums = [
                sum(int(g["defense"][metric]) - int(g["ordinary"][metric]) for g in p["seats"])
                for p in boards
            ]
            contrasts[metric] = {
                "difference": sum(sums) / len(seats),
                "board_bootstrap_95": _interval(sums),
            }
        result[group] = {
            "games_per_arm": len(seats),
            "arms": arms,
            "flips": flips,
            "contrast": contrasts,
            "changes": sum(len(g["defense"]["changes"]) for g in seats),
            "games_with_changes": sum(bool(g["defense"]["changes"]) for g in seats),
            "mechanism": _mechanism([g["audit"] for g in seats if g["audit"]]),
        }
    return result


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _binding():
    files = (
        *sorted((ROOT / "src/colonist_rl").rglob("*.py")),
        ROOT / "uv.lock",
        Path(__file__),
        *(
            ROOT / "tools" / name
            for name in (
                "joint_strategy_match.py",
                "robber_victim_study.py",
                "turn_win_study.py",
                "catan_wave_mixed_study.py",
                "race_teacher_study.py",
            )
        ),
    )
    return {str(p.relative_to(ROOT)): _digest(p) for p in files}


def run(out, workers):
    out.mkdir(parents=True, exist_ok=False)
    sources = _binding()
    _write(
        out / "protocol.json",
        {
            "boards": BOARDS,
            "focal_seats": (0, 1, 2, 3),
            "arms": ARMS,
            "table": "even heuristic, odd mixed",
            "workers": workers,
            "parent": "guarded Knight/city",
            "no_domestic_offers": True,
            "source_sha256": sources,
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "audit": "first changed decision in first affected seat per board, two common futures",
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
    if sources != _binding():
        raise ValueError("study source changed during play")
    _write(out / "result.json", {"groups": summarize(packets), "packet_sha256": receipts})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/multi-plan-wave/army-defense"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
