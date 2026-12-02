"""Paired offer-on gameplay and short accept/reject branches for the trade veto."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.incoming_trade_risk import IncomingTradeRiskPolicy, assess_incoming
from colonist_rl.simulator import corrected_game, require_corrected_game
from colonist_rl.training import _MatchDriver
from tools.race_teacher_study import _interval

AUDIT_BOARDS = tuple(range(169040000, 169040008))
PILOT_BOARDS = tuple(range(169040100, 169040112))
ARMS = ("raw", "score", "risk")
LINEUP = ("heuristic",) * 3
_CHANCE_DRAWS = 2


def _write(path: Path, value):
    with path.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _changed_action(arm, baseline, view, assessment):
    return IncomingTradeRiskPolicy(response=arm).respond(view, baseline, assessment).kind


def _public_points(view, seat):
    return next(p.victory_points for p in view.players if p.player_id == seat)


def _branch(driver, root, seed, baseline):
    local = deepcopy(driver)
    env = local.env
    env._rng_state = random.Random(seed).getstate()
    before = local.view
    focal, proposer = before.player_id, before.context.offer.proposer
    proposer_turn = before.context.turn_number
    legal = next(a for a in before.legal_actions if a == root)
    result = local.step(legal)
    proposer_vp = _public_points(before, proposer)
    initial_proposer_vp = proposer_vp
    focal_vp = before.own_victory_points
    steps = 1
    while not (result.terminated or result.truncated):
        if steps >= 256:
            raise RuntimeError("offer continuation exceeded its two-turn observation window")
        local.maybe_offer()
        view = local.view
        action = baseline.act(view) if view.player_id == focal else local.opponent_action()
        result = local.step(action)
        steps += 1
        if view.context.turn_number == proposer_turn:
            proposer_vp = max(proposer_vp, _public_points(result.observation, proposer))
        if action.kind == "END_TURN" and view.context.turn_owner == view.player_id == focal:
            break
    if result.truncated:
        raise RuntimeError("offer continuation truncated")
    return {
        "proposer_point_before_end_of_turn": proposer_vp > initial_proposer_vp,
        "proposer_won_before_focal_end": result.winner == proposer,
        "focal_vp_change": env.observe(focal).own_victory_points - focal_vp,
        "focal_won": result.winner == focal,
        "steps": steps,
    }


def _audit_board(board, out):
    cases, counts = [], Counter()
    for seat in range(4):
        actor = IncomingTradeRiskPolicy(response="raw")
        env = corrected_game()
        env.reset(seed=board)
        require_corrected_game(env)
        driver = _MatchDriver(
            env,
            seat,
            board,
            baseline="heuristic",
            opponent_lineup=LINEUP,
        )
        seen = set()
        while True:
            driver.maybe_offer()
            view = driver.view
            if view.player_id != seat:
                root = driver.opponent_action()
            else:
                root = actor.act(view)
                if view.context.kind == "TRADE_RESPONSE":
                    counts["incoming"] += 1
                    counts["affordable"] += any(
                        a.kind == "ACCEPT_TRADE" for a in view.legal_actions
                    )
                if root.kind == "ACCEPT_TRADE":
                    counts["raw_accepted"] += 1
                    risk = assess_incoming(view)
                    proposed = {arm: _changed_action(arm, root, view, risk) for arm in ARMS[1:]}
                    counts.update(
                        f"{arm}_veto"
                        for arm, action in proposed.items()
                        if action == "REJECT_TRADE"
                    )
                    group = (
                        "risk_veto"
                        if proposed["risk"] == "REJECT_TRADE"
                        else "score_only"
                        if proposed["score"] == "REJECT_TRADE"
                        else "control"
                    )
                    if group not in seen:
                        seen.add(group)
                        reject = next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
                        seeds = [
                            (board * 100_000 + seat * 10_000 + view.context.version) * 16 + k
                            for k in range(_CHANCE_DRAWS)
                        ]
                        row = {
                            "seat": seat,
                            "category": group,
                            "before": observation_to_dict(view),
                            "estimate": asdict(risk),
                            "decisions": proposed,
                            "chance_seeds": seeds,
                            "accept": [_branch(driver, root, chance, actor) for chance in seeds],
                            "reject": [_branch(driver, reject, chance, actor) for chance in seeds],
                        }
                        cases.append(row)
            if not any(root is legal for legal in view.legal_actions) and view.player_id == seat:
                raise ValueError("focal action outside exact menu")
            result = driver.step(root)
            if result.terminated or result.truncated:
                if result.truncated:
                    raise RuntimeError("audit source game truncated")
                break
    row = {"board": board, "counts": dict(counts), "cases": cases}
    _write(out / f"audit-{board}.json", row)
    return row


class _Focal:
    def __init__(self, arm):
        self.policy = IncomingTradeRiskPolicy(response=arm)

    def eval(self):
        return self

    def modules(self):
        return ()

    def act(self, view, memory=None, *, deterministic=True):
        action = self.policy.act(view)
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("focal action outside exact menu")
        return action, memory


def _pilot_board(board, out):
    rows = []
    for arm in ARMS:
        result = evaluate_blocks(
            _Focal(arm),
            board_seeds=[board],
            candidate="graph",
            opponent_lineup=LINEUP,
            corrected_topology=True,
            no_offers=False,
        )
        if result["resolved_games"] != 4:
            raise RuntimeError("offer-on board incomplete")
        rows.extend({"arm": arm, **row} for row in result["outcomes"])
    _write(out / f"games-{board}.json", rows)
    return rows


def _job(args):
    stage, board, out = args
    return (_audit_board if stage == "audit" else _pilot_board)(board, out)


def _summarize_audit(boards):
    counts = Counter()
    readout = {arm: Counter() for arm in ARMS[1:]}
    for board in boards:
        counts.update(board["counts"])
        for row in board["cases"]:
            counts["sampled_cases"] += 1
            for arm, counter in readout.items():
                if row["decisions"][arm] != "REJECT_TRADE":
                    continue
                counter["vetoed_cases"] += 1
                for accept, reject in zip(row["accept"], row["reject"], strict=True):
                    counter["paired_worlds"] += 1
                    for label, key in (
                        ("rival_points_prevented", "proposer_point_before_end_of_turn"),
                        ("rival_wins_prevented", "proposer_won_before_focal_end"),
                    ):
                        counter[label] += int(accept[key]) - int(reject[key])
                    counter["focal_points_lost"] += (
                        accept["focal_vp_change"] - reject["focal_vp_change"]
                    )
                    counter["focal_wins_lost"] += int(accept["focal_won"]) - int(
                        reject["focal_won"]
                    )
    return {"counts": dict(counts), "paired_veto_readout": {a: dict(v) for a, v in readout.items()}}


def _summarize_pilot(boards):
    rows = [row for board in boards for row in board]
    result = {}
    for arm in ARMS:
        selected = [row for row in rows if row["arm"] == arm]
        result[arm] = {
            "games": len(selected),
            "wins": sum(row["won"] for row in selected),
            "mean_vp": sum(row["victory_points"] for row in selected) / len(selected),
            "focal_offers": sum(row["trade_responses"] for row in selected),
            "accepts": sum(row["action_kind_counts"].get("ACCEPT_TRADE", 0) for row in selected),
        }
    contrasts = {}
    for control in ARMS[:2]:
        deltas = [
            sum(row["won"] for row in board if row["arm"] == "risk")
            - sum(row["won"] for row in board if row["arm"] == control)
            for board in boards
        ]
        contrasts[control] = {
            "win_difference": sum(deltas) / (4 * len(deltas)),
            "board_interval": _interval(deltas),
        }
    return {"arms": result, "risk_contrasts": contrasts}


def run(stage, out, workers):
    out.mkdir(parents=True, exist_ok=False)
    boards = AUDIT_BOARDS if stage == "audit" else PILOT_BOARDS
    code = Path(__file__).resolve()
    policy = code.parents[1] / "src/colonist_rl/incoming_trade_risk.py"
    intent = {
        "stage": stage,
        "boards": boards,
        "arms": ARMS,
        "workers": workers,
        "offers": "three fixed heuristic opponents, at most one offered per opponent turn",
        "engine": corrected_game().backend_version,
        "topology_sha256": topology_shim_sha256(),
        "source": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (code, policy)},
    }
    _write(out / "intent.json", intent)
    started = time.monotonic()
    results = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for board, result in zip(
            boards, pool.map(_job, [(stage, board, out) for board in boards]), strict=True
        ):
            print(f"{stage} resolved board {board}", flush=True)
            results.append(result)
    summary = (_summarize_audit if stage == "audit" else _summarize_pilot)(results)
    summary.update(intent=intent, elapsed_seconds=time.monotonic() - started)
    _write(out / "result.json", summary)
    print(json.dumps(summary, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("audit", "pilot"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.stage, args.out, args.workers)


if __name__ == "__main__":
    main()
