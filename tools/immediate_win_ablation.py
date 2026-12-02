"""Ablate an immediate-win guard and bounded search on matched Catan games."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from colonist_rl.board import RulesConfig
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.immediate_turn_win import immediate_win_action
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.turn_win_search import TurnWinDecision, TurnWinPolicy
from tools.incumbent_turn_proof_study import (
    _IMMEDIATE_CANDIDATES,
    _audit_route,
    _paired_outcomes,
    _raw_turn,
    _source_hashes,
)
from tools.turn_win_study import _action, _driver, _latency, _step, _write

SEEDS = tuple(range(169150000, 169150016))
ARMS = ("raw", "immediate", "full")
CONTRASTS = (("immediate", "raw"), ("full", "raw"), ("full", "immediate"))
_ROOT = Path(__file__).resolve().parents[1]


class _ProofArm:
    def __init__(self, arm):
        self.raw = PublicTurnPlannerPolicy()
        self.full = TurnWinPolicy(self.raw) if arm == "full" else None

    def decide(self, view):
        immediate = immediate_win_action(view)
        if immediate is not None:
            return TurnWinDecision(immediate, "immediate_guard", (immediate,))
        if self.full is not None:
            return self.full.decide(view)
        return TurnWinDecision(self.raw.act(view), "parent")

    def act(self, view):
        return self.decide(view).action


def _game(seed, seat, arm):
    driver = _driver(seed, seat)
    raw = PublicTurnPlannerPolicy()
    treatment = None if arm == "raw" else _ProofArm(arm)
    controls = {
        control: raw if control == "raw" else _ProofArm(control)
        for active, control in CONTRASTS
        if active == arm
    }
    changes = {control: {} for control in controls}
    latency, near_latency, trace, proofs, immediate_misses = [], [], [], [], []
    counts = Counter()
    result = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        turn = view.context.turn_number
        version = view.context.version
        if view.rules != RulesConfig.standard() or view.context.kind == "TRADE_RESPONSE":
            raise ValueError(f"unexpected rules or offer on {seed}/{seat}/{arm}/{version}")
        if view.player_id != seat:
            action = driver.opponent_action()
        else:
            near_ten = view.own_victory_points >= view.rules.victory_points - 3
            start = perf_counter()
            choice = treatment.decide(view) if treatment is not None else None
            action = choice.action if choice is not None else raw.act(view)
            elapsed = (perf_counter() - start) * 1000
            _action(view, action)
            latency.append(elapsed)
            if near_ten and view.context.kind in ("TURN", "PLAY_TURN") and view.context.has_rolled:
                near_latency.append(elapsed)
            if near_ten and view.context.turn_owner == seat:
                options = [
                    legal for legal in view.legal_actions if legal.kind in _IMMEDIATE_CANDIDATES
                ]
                winning = [
                    legal
                    for legal in options
                    if _audit_route(driver.env, (legal,))["status"] == "win"
                ]
                counts["immediate_actions_checked"] += len(options)
                if winning:
                    counts["immediate_win_decisions"] += 1
                    if action not in winning:
                        immediate_misses.append(
                            {
                                "version": version,
                                "turn": turn,
                                "has_rolled": view.context.has_rolled,
                                "action": asdict(action),
                                "winning_actions": [asdict(legal) for legal in winning],
                            }
                        )
            if choice is not None:
                counts[f"decision:{choice.reason}"] += 1
                counts[f"search:{choice.search_status}"] += 1
                if choice.route:
                    audit = _audit_route(driver.env, choice.route)
                    if choice.route[0] is not action or audit["status"] != "win":
                        raise ValueError(f"invalid proof on {seed}/{seat}/{arm}/{version}: {audit}")
                    proofs.append(
                        {
                            **audit,
                            "version": version,
                            "turn": turn,
                            "has_rolled": view.context.has_rolled,
                            "known_vp_before": view.own_victory_points,
                            "reason": choice.reason,
                            "search_nodes": choice.nodes,
                        }
                    )
                    for control, policy in controls.items():
                        alternative = _action(view, policy.act(view))
                        if action is alternative:
                            continue
                        turns = changes[control]
                        if turn not in turns:
                            turns[turn] = {"replay": _raw_turn(driver, policy), "changes": []}
                        turns[turn]["changes"].append(
                            {
                                "version": version,
                                "control_action": asdict(alternative),
                                "treatment_action": asdict(action),
                                "reason": choice.reason,
                            }
                        )
        trace.append((view.player_id, action))
        result = _step(driver, action)
    if (
        not result.terminated
        or result.truncated
        or result.winner is None
        or driver.offers
        or driver.trade_responses
    ):
        raise ValueError(f"incomplete or offer-enabled game on {seed}/{seat}/{arm}")
    for turns in changes.values():
        for changed_turn, opportunity in turns.items():
            opportunity["same_turn_win"] = result.winner == seat and turn == changed_turn
    return (
        {
            "terminated": result.terminated,
            "truncated": result.truncated,
            "winner": result.winner,
            "won": result.winner == seat,
            "winning_turn": turn,
            "offer_count": driver.offers,
            "trade_responses": driver.trade_responses,
            "steps": driver.env.version,
            "focal_vp": driver.env._actual_vp()[seat],
            "latency_ms": latency,
            "near_ten_post_roll_ms": near_latency,
            "audit_counts": dict(counts),
            "immediate_win_misses": immediate_misses,
            "validated_proofs": proofs,
            "changes": changes,
        },
        trace,
    )


def _check_first_disagreement(seed, seat, active, control, rows, traces):
    treatment, baseline = rows[active], rows[control]
    opportunities = treatment["changes"][control]
    divergence = next(
        (i for i, pair in enumerate(zip(traces[active], traces[control])) if pair[0] != pair[1]),
        None,
    )
    if divergence is None:
        if (
            opportunities
            or traces[active] != traces[control]
            or treatment["winner"] != baseline["winner"]
        ):
            raise ValueError(f"identical prefixes have inconsistent outcomes on {seed}/{seat}")
    else:
        turn, opportunity = next(iter(opportunities.items()))
        first = opportunity["changes"][0]
        if (
            first["version"] != divergence
            or (traces[active][divergence][0], traces[control][divergence][0]) != (seat, seat)
            or first["treatment_action"] != asdict(traces[active][divergence][1])
            or first["control_action"] != asdict(traces[control][divergence][1])
            or opportunity["replay"]["same_turn_win"]
            != (baseline["won"] and baseline["winning_turn"] == turn)
        ):
            raise ValueError(
                f"first action difference failed parity on {seed}/{seat}/{active}/{control}"
            )
    return divergence


def _board(job):
    seed, out = job
    games = []
    for seat in range(4):
        rows, traces = {}, {}
        for arm in ARMS:
            rows[arm], traces[arm] = _game(seed, seat, arm)
        first = {
            f"{active}_vs_{control}": _check_first_disagreement(
                seed, seat, active, control, rows, traces
            )
            for active, control in CONTRASTS
        }
        games.append({"seat": seat, "first_disagreements": first, **rows})
    row = {"seed": seed, "games": games}
    _write(Path(out) / f"board-{seed}.json", row)
    return row


def _summary(boards):
    games = [game for board in boards for game in board["games"]]
    summary = {
        "boards": [board["seed"] for board in boards],
        "games_per_arm": len(games),
        "arms": {},
        "paired": {},
    }
    for arm in ARMS:
        rows = [game[arm] for game in games]
        counts = sum((Counter(row["audit_counts"]) for row in rows), Counter())
        misses = [miss for row in rows for miss in row["immediate_win_misses"]]
        summary["arms"][arm] = {
            "wins": sum(row["won"] for row in rows),
            "audit_counts": dict(counts),
            "missed_immediate_wins": len(misses),
            "missed_pre_roll_immediate_wins": sum(not miss["has_rolled"] for miss in misses),
            "validated_multi_action_proofs": sum(
                len(proof["steps"]) > 1 for row in rows for proof in row["validated_proofs"]
            ),
            "overall_ms": _latency([ms for row in rows for ms in row["latency_ms"]]),
            "near_ten_post_roll_ms": _latency(
                [ms for row in rows for ms in row["near_ten_post_roll_ms"]]
            ),
        }
    for active, control in CONTRASTS:
        paired = _paired_outcomes(
            [
                {
                    "seed": board["seed"],
                    "games": [
                        {"seat": game["seat"], "raw": game[control], "raw_with_proof": game[active]}
                        for game in board["games"]
                    ],
                }
                for board in boards
            ]
        )
        turns = [turn for game in games for turn in game[active]["changes"][control].values()]
        paired.update(
            {
                "changed_turns": len(turns),
                "changed_actions": sum(len(turn["changes"]) for turn in turns),
                "same_turn_wins_treatment": sum(turn["same_turn_win"] for turn in turns),
                "same_turn_wins_control_replayed": sum(
                    turn["replay"]["same_turn_win"] for turn in turns
                ),
            }
        )
        summary["paired"][f"{active}_vs_{control}"] = paired
    return summary


def _hashes():
    hashes = _source_hashes()
    hashes[str(Path(__file__).resolve().relative_to(_ROOT))] = hashlib.sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    return hashes


def run(out, workers, smoke):
    start = perf_counter()
    seeds = (7,) if smoke else SEEDS
    hashes = _hashes()
    out.mkdir(parents=True, exist_ok=False)
    _write(
        out / "intent.json",
        {
            "schema": "colonist-rl.immediate-win-ablation/1",
            "role": "excluded_smoke" if smoke else "fresh_proof_ablation",
            "board_seeds": seeds,
            "focal_seats": list(range(4)),
            "arms": {
                "raw": "PublicTurnPlannerPolicy()",
                "immediate": "Immediate guard, then raw",
                "full": "Same immediate guard, then existing TurnWinPolicy(raw)",
            },
            "opponent_lineup": ("heuristic",) * 3,
            "domestic_offers": False,
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "standard_rules": asdict(RulesConfig.standard()),
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=_ROOT, text=True
            ).strip(),
            "source_sha256": hashes,
            "workers": workers,
        },
    )
    boards = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(_board, ((seed, out) for seed in seeds)):
            boards.append(row)
            print(f"board {row['seed']} complete across four seats and three arms", flush=True)
    if [row["seed"] for row in boards] != list(seeds) or hashes != _hashes():
        raise ValueError("seed schedule or source fingerprint changed")
    summary = _summary(boards)
    summary["wall_seconds"] = perf_counter() - start
    _write(out / "result.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2))
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, args.smoke)


if __name__ == "__main__":
    main()
