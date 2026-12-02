"""Compare the raw public planner with that same planner plus turn-win proofs."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import perf_counter

from colonist_rl.board import RulesConfig
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.turn_win_search import TurnWinPolicy
from tools.turn_win_study import _action, _driver, _latency, _paired_interval, _step, _write

SEEDS = tuple(range(169110000, 169110032))
ARMS = ("raw", "raw_with_proof")
_LINEUP = ("heuristic",) * 3
_IMMEDIATE_CANDIDATES = {"BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "PLAY_KNIGHT_CARD"}
_ROOT = Path(__file__).resolve().parents[1]


def _audit_route(env, route):
    clone = deepcopy(env)
    initial = clone.observe()
    steps = []
    status = "no_win"
    for index, intention in enumerate(route):
        view = clone.observe()
        if (
            view.player_id != initial.player_id
            or view.context.turn_number != initial.context.turn_number
        ):
            status = "turn_changed"
            break
        matching = [action for action in view.legal_actions if action == intention]
        if len(matching) != 1:
            status = "illegal_step"
            break
        result = clone.step(matching[0])
        steps.append(
            {
                "action": asdict(matching[0]),
                "version": view.context.version,
                "known_vp_after": clone.observe(initial.player_id).own_victory_points,
            }
        )
        if result.terminated:
            if result.winner != initial.player_id:
                status = "wrong_winner"
            elif index + 1 != len(route):
                status = "steps_after_win"
            else:
                status = "win"
            break
        if result.truncated:
            status = "truncated"
            break
    return {"status": status, "steps": steps}


def _raw_turn(driver, raw):
    branch = deepcopy(driver)
    root = branch.view
    steps = []
    while (
        view := branch.view
    ).player_id == root.player_id and view.context.turn_number == root.context.turn_number:
        action = _action(view, raw.act(view))
        steps.append({"version": view.context.version, "action": asdict(action)})
        result = _step(branch, action)
        if result.terminated or result.truncated:
            return {
                "same_turn_win": result.terminated and result.winner == root.player_id,
                "steps": steps,
            }
    return {"same_turn_win": False, "steps": steps}


def _game(seed, seat, arm):
    driver = _driver(seed, seat)
    raw = PublicTurnPlannerPolicy()
    policy = TurnWinPolicy(raw, search=True, follow_through=True) if arm == ARMS[1] else None
    counts = Counter()
    latency, near_latency, trace, proofs, immediate_misses = [], [], [], [], []
    changed_turns = {}
    result = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        version = view.context.version
        turn = view.context.turn_number
        if view.rules != RulesConfig.standard() or view.context.kind == "TRADE_RESPONSE":
            raise ValueError(f"unexpected rules or offer on {seed}/{seat}/{arm}/{version}")
        if view.player_id != seat:
            action = driver.opponent_action()
        else:
            near_ten = view.own_victory_points + 3 >= view.rules.victory_points
            start = perf_counter()
            choice = policy.decide(view) if policy is not None else None
            action = choice.action if choice is not None else raw.act(view)
            elapsed = (perf_counter() - start) * 1000
            _action(view, action)
            latency.append(elapsed)
            if near_ten and view.context.kind in ("TURN", "PLAY_TURN") and view.context.has_rolled:
                near_latency.append(elapsed)
            if near_ten and view.context.turn_owner == seat:
                candidates = [a for a in view.legal_actions if a.kind in _IMMEDIATE_CANDIDATES]
                counts["immediate_actions_checked"] += len(candidates)
                winning = [
                    a for a in candidates if _audit_route(driver.env, (a,))["status"] == "win"
                ]
                if winning:
                    counts["immediate_win_decisions"] += 1
                    if action not in winning:
                        immediate_misses.append(
                            {
                                "version": version,
                                "turn": turn,
                                "action": asdict(action),
                                "winning_actions": [asdict(a) for a in winning],
                            }
                        )
            if choice is not None:
                counts[f"decision:{choice.reason}"] += 1
                counts[f"search:{choice.search_status}"] += 1
            if choice is not None and choice.route:
                if choice.route[0] is not action:
                    raise ValueError(f"proof root differs on {seed}/{seat}/{version}")
                audit = _audit_route(driver.env, choice.route)
                if audit["status"] != "win":
                    raise ValueError(f"invalid proof on {seed}/{seat}/{version}: {audit}")
                proofs.append(
                    {
                        **audit,
                        "turn": turn,
                        "version": version,
                        "known_vp_before": view.own_victory_points,
                        "reason": choice.reason,
                        "search_nodes": choice.nodes,
                    }
                )

                # For this parent, every decision without a proof returns raw.act(view).
                # Compare overrides on the same menu, outside both latency samples.
                alternative = _action(view, raw.act(view))
                if action is not alternative:
                    if turn not in changed_turns:
                        changed_turns[turn] = {"raw_replay": _raw_turn(driver, raw), "changes": []}
                    changed_turns[turn]["changes"].append(
                        {
                            "version": version,
                            "raw_action": asdict(alternative),
                            "proof_action": asdict(action),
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
    for changed_turn, opportunity in changed_turns.items():
        opportunity["same_turn_win"] = result.winner == seat and turn == changed_turn
    return (
        {
            "winner": result.winner,
            "won": result.winner == seat,
            "winning_turn": turn,
            "terminated": result.terminated,
            "truncated": result.truncated,
            "offers": driver.offers,
            "trade_responses": driver.trade_responses,
            "steps": driver.env.version,
            "focal_vp": driver.env._actual_vp()[seat],
            "decision_latency_ms": latency,
            "near_ten_post_roll_latency_ms": near_latency,
            "audit_counts": dict(counts),
            "immediate_win_misses": immediate_misses,
            "validated_proofs": proofs,
            "changed_turns": changed_turns,
        },
        trace,
    )


def _board(job):
    seed, out = job
    games = []
    for seat in range(4):
        raw, raw_trace = _game(seed, seat, ARMS[0])
        proof, proof_trace = _game(seed, seat, ARMS[1])
        divergence = next(
            (index for index, pair in enumerate(zip(raw_trace, proof_trace)) if pair[0] != pair[1]),
            None,
        )
        if divergence is None:
            if (
                raw_trace != proof_trace
                or raw["winner"] != proof["winner"]
                or proof["changed_turns"]
            ):
                raise ValueError(f"identical prefixes have inconsistent outcomes on {seed}/{seat}")
        else:
            turn, first = next(iter(proof["changed_turns"].items()))
            change = first["changes"][0]
            if (
                divergence != change["version"]
                or raw_trace[divergence][0] != seat
                or proof_trace[divergence][0] != seat
                or asdict(raw_trace[divergence][1]) != change["raw_action"]
                or asdict(proof_trace[divergence][1]) != change["proof_action"]
                or first["raw_replay"]["same_turn_win"]
                != (raw["winner"] == seat and raw["winning_turn"] == turn)
            ):
                raise ValueError(f"first difference failed exact-action parity on {seed}/{seat}")
        games.append(
            {
                "seat": seat,
                "first_common_prefix_disagreement": divergence,
                "raw": raw,
                "raw_with_proof": proof,
            }
        )

    row = {"seed": seed, "games": games}
    _write(Path(out) / f"board-{seed}.json", row)
    return row


def _paired_outcomes(boards):
    gained, lost, deltas, winner_change_boards = [], [], [], []
    for board in boards:
        changes = []
        for game in board["games"]:
            raw, proof = (game[arm] for arm in ARMS)
            delta = int(proof["won"]) - int(raw["won"])
            changes.append(delta)
            if delta:
                (gained if delta > 0 else lost).append(
                    {"board_seed": board["seed"], "seat": game["seat"]}
                )
        deltas.append(mean(changes))
        if any(game[ARMS[0]]["winner"] != game[ARMS[1]]["winner"] for game in board["games"]):
            winner_change_boards.append(board["seed"])
    return {
        "gained_games": gained,
        "lost_games": lost,
        "net_wins": len(gained) - len(lost),
        "board_win_rate_deltas": deltas,
        "win_rate_difference": mean(deltas),
        "board_bootstrap_95_interval": _paired_interval(deltas),
        "boards_with_any_final_winner_change": len(winner_change_boards),
        "final_winner_change_board_seeds": winner_change_boards,
        "zero_change_one_sided_95_upper_by_board": (
            1 - 0.05 ** (1 / len(boards)) if not winner_change_boards else None
        ),
    }


def _summary(boards):
    games = [game for board in boards for game in board["games"]]
    result = {
        "boards": [board["seed"] for board in boards],
        "matched_games_per_arm": len(games),
        "arms": {},
        "paired": _paired_outcomes(boards),
    }
    for arm in ARMS:
        rows = [game[arm] for game in games]
        counts = sum((Counter(row["audit_counts"]) for row in rows), Counter())
        result["arms"][arm] = {
            "wins": sum(row["won"] for row in rows),
            "offers": sum(row["offers"] for row in rows),
            "trade_responses": sum(row["trade_responses"] for row in rows),
            "decision_latency_ms": _latency(
                [ms for row in rows for ms in row["decision_latency_ms"]]
            ),
            "near_ten_post_roll_latency_ms": _latency(
                [ms for row in rows for ms in row["near_ten_post_roll_latency_ms"]]
            ),
            "audit_counts": dict(counts),
            "missed_immediate_win_decisions": sum(len(row["immediate_win_misses"]) for row in rows),
            "validated_multi_action_proofs": sum(
                len(proof["steps"]) > 1 for row in rows for proof in row["validated_proofs"]
            ),
        }

    treated = [game[ARMS[1]] for game in games]
    opportunities = [turn for game in treated for turn in game["changed_turns"].values()]
    first_opportunities = [
        next(iter(game["changed_turns"].values())) for game in treated if game["changed_turns"]
    ]
    result["exact_action_comparison"] = {
        "boards_with_changes": sum(
            any(game[ARMS[1]]["changed_turns"] for game in board["games"]) for board in boards
        ),
        "games_with_common_prefix_disagreement": len(first_opportunities),
        "changed_treatment_decisions": sum(len(turn["changes"]) for turn in opportunities),
        "changed_treatment_turns": len(opportunities),
        "same_turn_raw_replays": sum(turn["raw_replay"]["same_turn_win"] for turn in opportunities),
        "same_turn_proof_wins": sum(turn["same_turn_win"] for turn in opportunities),
        "first_disagreement_same_turn_raw": sum(
            turn["raw_replay"]["same_turn_win"] for turn in first_opportunities
        ),
        "first_disagreement_same_turn_proof": sum(
            turn["same_turn_win"] for turn in first_opportunities
        ),
    }
    return result


def _source_hashes():
    files = [
        *sorted((_ROOT / "src/colonist_rl").rglob("*.py")),
        _ROOT / "uv.lock",
        Path(__file__).resolve(),
        _ROOT / "tools/turn_win_study.py",
    ]
    return {
        str(path.relative_to(_ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in files
    }


def run(out, workers, smoke):
    start = perf_counter()
    seeds = (7,) if smoke else SEEDS
    hashes = _source_hashes()
    out.mkdir(parents=True, exist_ok=False)
    _write(
        out / "intent.json",
        {
            "schema": "colonist-rl.incumbent-turn-proof/1",
            "role": "excluded_smoke" if smoke else "fresh_incumbent_proof",
            "board_seeds": seeds,
            "focal_seats": list(range(4)),
            "arms": ARMS,
            "opponents": _LINEUP,
            "no_offers": True,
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
            print(f"board {row['seed']} complete across four seats and two arms", flush=True)
    if [row["seed"] for row in boards] != list(seeds) or hashes != _source_hashes():
        raise ValueError("seed schedule or source fingerprint changed")
    result = _summary(boards)
    result["wall_seconds"] = perf_counter() - start
    _write(out / "result.json", result)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2))
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, args.smoke)


if __name__ == "__main__":
    main()
