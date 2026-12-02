"""Evaluate the frozen two-turn pivot against guarded raw on untouched boards."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from itertools import pairwise
from pathlib import Path

from colonist_rl.joint_strategy import STRATEGIES, GuardedStrategy
from colonist_rl.race_action_effects import _key
from colonist_rl.short_pivot import (
    COOLDOWN_OWN_TURNS,
    DURATION_OWN_TURNS,
    ShortPivotModel,
    ShortPivotPolicy,
)
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.midgame_pivot_study import _board_interval
from tools.race_teacher_study import _bytes, _source, _write
from tools.short_pivot_study import CALIBRATION_BOARDS, FRESH_BOARDS


class _AuditedActor:
    """Cross-check journal actions against the actions the match actually receives."""

    def __init__(self, policy):
        self.policy = policy

    def act(self, view):
        action = self.policy.act(view)
        audit = self.policy.audit()
        for field in ("triggers", "restores"):
            entries = audit[field]
            if (
                entries
                and entries[-1]["version"] == view.context.version
                and entries[-1]["action"] != asdict(action)
            ):
                raise ValueError("audited action differs from the played action")
        return action


def validate_audit(audit, last_turn, seats=4):
    triggers, restores = audit["triggers"], audit["restores"]
    duration = DURATION_OWN_TURNS * seats
    cooldown = COOLDOWN_OWN_TURNS * seats
    completed = [t for t in triggers if t["restore_turn"] <= last_turn]
    if len(completed) != len(restores):
        raise ValueError("live pivot missed its restore boundary")
    for trigger in triggers:
        if (
            trigger["turn"] + duration != trigger["restore_turn"]
            or trigger["action"] == trigger["incumbent_action"]
        ):
            raise ValueError("trigger duration or original-menu disagreement mismatch")
    for trigger, restore in zip(completed, restores, strict=True):
        if restore["turn"] != trigger["restore_turn"] or restore["version"] <= trigger["version"]:
            raise ValueError("pivot did not restore before the third own turn")
    for earlier, later in pairwise(triggers):
        if earlier["restore_turn"] + cooldown > later["turn"]:
            raise ValueError("pivot repeated before the cooldown elapsed")


def _board(job):
    index, board, model_path, out, incumbent = job
    table = ("heuristics", "mixed")[index % 2]
    model = ShortPivotModel.load(model_path)
    rows = []
    for seat in range(4):
        setup = new_match(board, seat, table)
        _, journal = play_setup(setup, "raw")
        seed = _key(board, 195, seat)
        games = {}
        for arm in (incumbent, "short"):
            driver = deepcopy(setup)
            tape = ChanceTape(seed, driver)
            policy = ShortPivotPolicy(incumbent, model) if arm == "short" else None
            actor = _AuditedActor(policy) if policy is not None else GuardedStrategy(incumbent)
            games[arm] = finish_game(driver, actor, tape)
            if policy is not None:
                audit = policy.audit()
                last_turn = driver.env.observe(seat).context.turn_number
                validate_audit(audit, last_turn)
                games[arm].update(audit=audit, last_turn=last_turn)
        baseline, short = games[incumbent], games["short"]
        if any(a != b for a, b in zip(baseline["rolls"], short["rolls"])):
            raise ValueError("matched trajectories did not share their dice")
        if short["audit"]["trigger_count"] == 0 and any(
            baseline[k] != short[k] for k in ("trace_sha256", "winner", "steps", "focal_vp")
        ):
            raise ValueError("zero-trigger live game diverged from its guarded incumbent")
        rows.append(
            {
                "board": board,
                "seat": seat,
                "table": table,
                "chance_seed": seed,
                "setup": journal,
                "games": games,
                "applied_deltas": (int(short["won"]) - int(baseline["won"]),),
            }
        )
    _write(Path(out) / f"board-{board}.json", rows)
    return rows


def _summary(rows, incumbent="raw"):
    changed = Counter(delta for r in rows for delta in r["applied_deltas"])
    short_audits = [r["games"]["short"]["audit"] for r in rows]
    reasons = Counter(tag for a in short_audits for t in a["triggers"] for tag in t["tags"])
    return {
        "pairs": len(rows),
        f"{incumbent}_wins": sum(r["games"][incumbent]["won"] for r in rows),
        "short_wins": sum(r["games"]["short"]["won"] for r in rows),
        "paired_win_gains": changed[1],
        "paired_win_losses": changed[-1],
        "board_bootstrap_interval": _board_interval(rows),
        "games_with_entries": sum(a["trigger_count"] > 0 for a in short_audits),
        "entries": sum(a["trigger_count"] for a in short_audits),
        "restores": sum(a["restored_count"] for a in short_audits),
        "scored": sum(a["scored"] for a in short_audits),
        "entry_tags": dict(reasons),
        f"{incumbent}_mean_vp": sum(r["games"][incumbent]["focal_vp"] for r in rows) / len(rows),
        "short_mean_vp": sum(r["games"]["short"]["focal_vp"] for r in rows) / len(rows),
    }


def run(out, model_path, workers, incumbent="raw"):
    frozen = json.loads(model_path.read_bytes())
    if tuple(frozen["calibration_boards"]) != CALIBRATION_BOARDS or set(
        frozen["calibration_boards"]
    ) & set(FRESH_BOARDS):
        raise ValueError("unexpected calibration boards or holdout leakage")
    ShortPivotModel.load(model_path)
    out.mkdir(parents=True, exist_ok=False)
    model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
    source = _source()
    source["runner"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    source["common_runner"] = hashlib.sha256(
        Path(__file__).with_name("joint_strategy_match.py").read_bytes()
    ).hexdigest()
    _write(
        out / "intent.json",
        {
            "fresh_boards": FRESH_BOARDS,
            "incumbent": incumbent,
            "calibration_overlap": [],
            "frozen_model_sha256": model_sha256,
            "source": source,
        },
    )
    rows = []
    jobs = [(i, board, model_path, out, incumbent) for i, board in enumerate(FRESH_BOARDS)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for block in pool.map(_board, jobs):
            rows.extend(block)
            print(f"standalone fresh board {block[0]['board']} complete", flush=True)
    if {(r["board"], r["seat"]) for r in rows} != {(b, s) for b in FRESH_BOARDS for s in range(4)}:
        raise ValueError("standalone holdout did not finish all four seats")
    if hashlib.sha256(model_path.read_bytes()).hexdigest() != model_sha256:
        raise ValueError("model mutated during holdout")
    report = _summary(rows, incumbent) | {
        "by_table": {
            table: _summary([r for r in rows if r["table"] == table], incumbent)
            for table in ("heuristics", "mixed")
        },
        "frozen_model_sha256": model_sha256,
    }
    _write(out / "summary.json", report)
    (out / "rows.json.gz").write_bytes(gzip.compress(_bytes(rows), mtime=0))
    print(json.dumps(report, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--incumbent", choices=STRATEGIES, default="raw")
    args = parser.parse_args()
    run(args.out, args.model, args.workers, args.incumbent)


if __name__ == "__main__":
    main()
