"""Evaluate one frozen public purchase gate against raw on fresh matched seats."""

from __future__ import annotations

import argparse
import json
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.buy_point_gate import prefer_point_path
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.contracts import DEVELOPMENT_CARDS
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import BUY, TRADE
from colonist_rl.race_ssl import public_forecast_view
from colonist_rl.simulator import corrected_game
from tools.catan_wave_mixed_study import MIXED_ORDERS, PortfolioOpponent, _p95
from tools.race_action_effects_study import digest, write_json
from tools.turn_win_study import _action, _driver

ARMS = ("raw", "buy_gate")
TABLES = {
    "heuristic": tuple(range(169160000, 169160016)),
    "mixed": tuple(range(169160100, 169160112)),
}
ROOT = Path(__file__).resolve().parents[1]
CALIBRATION = Path("/private/tmp/ctn-race-ssl/runs/follow-up-wave/effects/train")


def _calibration(train: Path) -> dict:
    result = {}
    for board in range(169130000, 169130016):
        path = train / f"{board}.json"
        packet = json.loads(path.read_text())
        if packet["board"] != board:
            raise ValueError("unexpected calibration board")
        matched = []
        for case in packet["cases"]:
            view = view_from_dict(case["observation"])
            buy = view.legal_actions[case["raw_index"]]
            alternate = prefer_point_path(view, buy)
            if alternate is None:
                continue
            index = next(i for i, a in enumerate(view.legal_actions) if a is alternate.action)
            if index not in case["indices"]:
                continue
            raw_pos = case["indices"].index(case["raw_index"])
            new_pos = case["indices"].index(index)
            values = [
                (
                    o[new_pos]["own_feasible"]
                    - o[raw_pos]["own_feasible"]
                    - 0.5 * (o[new_pos]["rival_point"] - o[raw_pos]["rival_point"])
                    - (o[new_pos]["rival_win"] - o[raw_pos]["rival_win"]),
                    o[new_pos]["own_point"] - o[raw_pos]["own_point"],
                )
                for o in case["outcomes"]
            ]
            matched.append(
                {
                    "version": case["version"],
                    **asdict(alternate),
                    "utility_difference": mean(r[0] for r in values),
                    "point_difference": mean(r[1] for r in values),
                }
            )
        result[board] = {"sha256": digest(path), "matched": matched}
    return result


def _lineup(table, board, seat):
    if table == "mixed":
        return MIXED_ORDERS[((board - TABLES["mixed"][0]) * 4 + seat) % len(MIXED_ORDERS)]
    return ("heuristic",) * 3


def _game(table, board, seat, arm):
    driver = _driver(board, seat)
    lineup = _lineup(table, board, seat)
    for offset, role in enumerate(lineup, 1):
        if role != "heuristic":
            driver.policies[(seat + offset) % 4] = PortfolioOpponent(role)
    raw = PublicTurnPlannerPolicy()
    changes, decisions, buy_times, times, trace = [], [], [], [], []
    turn_end = {}
    result = None
    override_turn = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        version = view.context.version
        turn = view.context.turn_number
        focal = view.player_id == seat
        if focal:
            start = perf_counter()
            intended = raw.act(view)
            choice = (
                prefer_point_path(view, intended)
                if arm == "buy_gate" and turn != override_turn
                else None
            )
            action = _action(view, choice.action if choice is not None else intended)
            elapsed = (perf_counter() - start) * 1000
            times.append(elapsed)
            if intended.kind == BUY:
                buy_times.append(elapsed)
            if choice is not None:
                override_turn = turn
                changes.append(
                    {
                        "reason": "trade_preserves_point_path"
                        if action.kind == TRADE
                        else "end_preserves_point_path",
                        "version": version,
                        "turn": turn,
                        "raw_action": asdict(intended),
                        "observation": observation_to_dict(public_forecast_view(view)),
                        **asdict(choice),
                    }
                )
        else:
            action = driver.opponent_action()
        result = driver.step(action)
        seen = driver.env.observe(seat)
        trace.append((view.player_id, action))
        if seen.context.turn_number != turn or result.terminated:
            turn_end[turn] = seen.own_victory_points
        if focal:
            draw = None
            if action.kind == BUY:
                drawn = [
                    card
                    for card, old, new in zip(
                        DEVELOPMENT_CARDS, view.development, seen.development, strict=True
                    )
                    if new > old
                ]
                if len(drawn) != 1:
                    raise ValueError("BUY must give the actor exactly one development card")
                draw = drawn[0]
            decisions.append(
                {
                    "version": version,
                    "turn": turn,
                    "action": asdict(action),
                    "vp_after": seen.own_victory_points,
                    "draw": draw,
                }
            )
    if not result.terminated or result.truncated or driver.offers or result.winner is None:
        raise ValueError("all games must resolve with no domestic offers")
    return {
        "table": table,
        "board": board,
        "seat": seat,
        "arm": arm,
        "opponents": lineup,
        "winner": result.winner,
        "final_vp": seen.own_victory_points,
        "terminal_turn": seen.context.turn_number,
        "decision_p95_ms": _p95(times),
        "raw_buy_p95_ms": _p95(buy_times),
        "raw_buy_decisions": len(buy_times),
        "changed_buy_decisions": len(changes),
        "changes": changes,
        "own_actions": decisions,
        "turn_end_vp": turn_end,
    }, trace


def _paired_game(job):
    raw, raw_trace = _game(*job, "raw")
    gate, gate_trace = _game(*job, "buy_gate")
    divergence = next((i for i, (a, b) in enumerate(zip(raw_trace, gate_trace)) if a != b), None)
    changes = gate["changes"]
    if not changes:
        if divergence is not None or raw_trace != gate_trace or raw["winner"] != gate["winner"]:
            raise ValueError("arms diverged without a logged BUY override")
        return {"raw": raw, "buy_gate": gate, "first_change": None}
    first = changes[0]
    if (
        divergence != first["version"]
        or raw_trace[divergence][0] != raw["seat"]
        or gate_trace[divergence][0] != raw["seat"]
        or asdict(raw_trace[divergence][1]) != first["raw_action"]
        or asdict(gate_trace[divergence][1]) != first["action"]
    ):
        raise ValueError("first trajectory difference must be the logged exact BUY override")
    turn = first["turn"]
    point_horizons = {"current": turn, "next": turn + 4, "third": turn + 12}
    case = {
        "version": divergence,
        "turn": turn,
        "reason": first["reason"],
        "raw_initial_draw": raw["own_actions"][
            next(i for i, d in enumerate(raw["own_actions"]) if d["version"] == divergence)
        ]["draw"],
        "later_changes": len(changes) - 1,
        "vp_at_horizons": {
            key: {
                name: game["turn_end_vp"].get(t)
                for name, game in (("raw", raw), ("buy_gate", gate))
            }
            for key, t in point_horizons.items()
        },
        "own_actions_through_next_turn": {
            name: [
                d
                for d in game["own_actions"]
                if d["version"] >= divergence and d["turn"] <= turn + 4
            ]
            for name, game in (("raw", raw), ("buy_gate", gate))
        },
    }
    return {"raw": raw, "buy_gate": gate, "first_change": case}


def _interval(values):
    rng = np.random.default_rng(169160)
    draws = rng.choice(values, size=(5_000, len(values))).mean(axis=1)
    return np.quantile(draws, (0.025, 0.975)).tolist()


def summarize(pairs, table, boards):
    indexed = {(p["raw"]["board"], p["raw"]["seat"]): p for p in pairs}
    if len(pairs) != 4 * len(boards) or set(indexed) != {(b, s) for b in boards for s in range(4)}:
        raise ValueError("incomplete matched board/seat panel")
    arms = {}
    for arm in ARMS:
        games = [pair[arm] for pair in pairs]
        buy_p95 = [g["raw_buy_p95_ms"] for g in games if g["raw_buy_p95_ms"] is not None]
        arms[arm] = {
            "wins": sum(g["winner"] == g["seat"] for g in games),
            "mean_final_vp": mean(g["final_vp"] for g in games),
            "mean_terminal_turn": mean(g["terminal_turn"] for g in games),
            "mean_game_p95_ms": mean(g["decision_p95_ms"] for g in games),
            "mean_game_raw_buy_p95_ms": mean(buy_p95) if buy_p95 else None,
            "buy_intents": sum(g["raw_buy_decisions"] for g in games),
            "realized_buys": sum(
                d["action"]["kind"] == BUY for g in games for d in g["own_actions"]
            ),
            "changed_decisions": sum(g["changed_buy_decisions"] for g in games),
        }
    outcomes = {}
    for endpoint, function in (
        ("winner", lambda game: game["winner"] == game["seat"]),
        ("final_vp", lambda game: game["final_vp"]),
    ):
        differences = []
        for board in boards:
            differences.append(
                mean(
                    function(indexed[(board, seat)]["buy_gate"])
                    - function(indexed[(board, seat)]["raw"])
                    for seat in range(4)
                )
            )
        outcomes[endpoint] = {
            "difference": mean(differences),
            "board_bootstrap_95": _interval(differences),
            "board_differences": differences,
        }

    flips = {"gained": [], "lost": []}
    horizons = {name: [] for name in ("current", "next", "third")}
    changed_games = [p for p in pairs if p["first_change"] is not None]
    reasons = Counter()
    for pair in changed_games:
        raw, gate = (pair[arm] for arm in ARMS)
        won_before = raw["winner"] == raw["seat"]
        won_after = gate["winner"] == gate["seat"]
        if won_before != won_after:
            flips["gained" if won_after else "lost"].append([raw["board"], raw["seat"]])
        reasons.update(c["reason"] for c in gate["changes"])
        for name, row in pair["first_change"]["vp_at_horizons"].items():
            if all(v is not None for v in row.values()):
                horizons[name].append(row["buy_gate"] - row["raw"])
    return {
        "table": table,
        "boards": boards,
        "games_per_arm": len(pairs),
        "arms": arms,
        "flips": flips,
        "paired_endpoints": outcomes,
        "boards_with_override": len({p["raw"]["board"] for p in changed_games}),
        "games_with_override": len(changed_games),
        "override_reasons": reasons,
        "follow_up_vp": {
            name: {
                "pairs_observed": len(values),
                "gain_tie_loss": [
                    sum(v > 0 for v in values),
                    values.count(0),
                    sum(v < 0 for v in values),
                ],
                "mean_difference": mean(values) if values else None,
            }
            for name, values in horizons.items()
        },
    }


def _source_hashes():
    paths = (
        *sorted((ROOT / "src/colonist_rl").rglob("*.py")),
        Path(__file__),
        ROOT / "tools/catan_wave_mixed_study.py",
        ROOT / "tools/turn_win_study.py",
        ROOT / "uv.lock",
    )
    return {str(path.relative_to(ROOT)): digest(path) for path in paths}


def run(out, workers, smoke, calibration):
    tables = {"heuristic": (7,)} if smoke else TABLES
    preregistered = _source_hashes()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "calibration.json", _calibration(calibration))
    write_json(
        out / "protocol.json",
        {
            "role": "excluded smoke" if smoke else "fresh evaluation",
            "code_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "source_sha256": preregistered,
            "calibration_sha256": digest(out / "calibration.json"),
            "boards": tables,
            "seats": (0, 1, 2, 3),
            "arms": ARMS,
            "workers": workers,
            "mixed_role_orders": MIXED_ORDERS,
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "domestic_offers": False,
            "override_limit_per_turn": 1,
        },
    )
    result = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for table, boards in tables.items():
            (out / table).mkdir()
            pairs, receipts = [], {}
            jobs = ((table, board, seat) for board in boards for seat in range(4))
            for pair in pool.map(_paired_game, jobs):
                raw = pair["raw"]
                path = out / table / f"{raw['board']}-{raw['seat']}.json"
                write_json(path, pair)
                receipts[str(path.relative_to(out))] = digest(path)
                pairs.append(pair)
                if len(pairs) % 4 == 0:
                    print(f"{table} {len(pairs) // 4}/{len(boards)} boards", flush=True)
            result[table] = summarize(pairs, table, boards)
            result[table]["journal_sha256"] = receipts
    if _source_hashes() != preregistered:
        raise ValueError("study source changed during gameplay")
    write_json(out / "result.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/opening-strategy-wave/buy"))
    parser.add_argument("--calibration", type=Path, default=CALIBRATION)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, args.smoke, args.calibration)


if __name__ == "__main__":
    main()
