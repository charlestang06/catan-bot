"""Matched race-to-ten gameplay, board-level uncertainty, and blind review."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import TOPOLOGY_SHIM_ID
from colonist_rl.engine_identity import BACKEND_VERSION
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.successor_features import successor_feature_values

ARMS = ("teacher", "raw", "heuristic")
SEEDS = {
    "smoke": (7,),
    "pilot": tuple(range(168521000, 168521012)),
    "confirmation": tuple(range(168521100, 168521164)),
}
SCHEMA = "colonist-rl.race-teacher-study/1"
_ROOT = Path(__file__).resolve().parents[1]


def _bytes(value):
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def _write(path, value):
    with path.open("xb") as out:
        out.write(_bytes(value))


def _sha(value):
    return hashlib.sha256(_bytes(value)).hexdigest()


def _source():
    source = _ROOT / "src" / "colonist_rl"
    return {
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=_ROOT, text=True
        ).strip(),
        "backend": f"{BACKEND_VERSION}+{TOPOLOGY_SHIM_ID}",
        "files": {
            name: hashlib.sha256((source / name).read_bytes()).hexdigest()
            for name in (
                "race_to_ten.py",
                "public_turn_planner.py",
                "catanatron_topology.py",
                "evaluation.py",
                "simulator.py",
                "successor_features.py",
            )
        },
        "runner": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


def _interval(deltas):
    rng = random.Random(20261202)
    size = len(deltas)
    boot = sorted(sum(rng.choices(deltas, k=size)) / (4 * size) for _ in range(10000))
    # Two one-sided contrasts with Bonferroni control. Report an upper
    # quantile as well for descriptive interpretation.
    return [boot[249], boot[9750]]


def summarize(role, seeds, rows):
    if role not in SEEDS or len(seeds) != len(SEEDS[role]) or len(set(seeds)) != len(seeds):
        raise ValueError("wrong number of distinct boards for the study role")
    required = {(arm, seed, seat) for arm in ARMS for seed in seeds for seat in range(4)}
    keyed = {(row["arm"], row["board_seed"], row["seat"]): row for row in rows}
    if len(rows) != len(required) or set(keyed) != required:
        raise ValueError("a complete matched panel is required")
    if any(
        not row["terminated"] or row["truncated"] or type(row["won"]) is not bool for row in rows
    ):
        raise ValueError("all games must be resolved before scoring the panel")
    wins = {arm: sum(r["won"] for r in rows if r["arm"] == arm) for arm in ARMS}
    counts = {arm: Counter() for arm in ARMS}
    for row in rows:
        counts[row["arm"]].update(row.get("action_kind_counts", {}))
    contrasts = {}
    for control in ARMS[1:]:
        deltas = [
            sum(
                keyed["teacher", board, seat]["won"] - keyed[control, board, seat]["won"]
                for seat in range(4)
            )
            for board in seeds
        ]
        contrasts[control] = {
            "extra_wins": sum(deltas),
            "rate_difference": sum(deltas) / (4 * len(seeds)),
            "board_interval": _interval(deltas) if len(seeds) >= 8 else None,
        }
    win_gate = (
        all(c["extra_wins"] >= 4 for c in contrasts.values())
        if role == "pilot"
        else all(
            c["rate_difference"] >= 0.08 and c["board_interval"][0] > 0 for c in contrasts.values()
        )
        if role == "confirmation"
        else False
    )
    return {
        "schema": SCHEMA,
        "role": role,
        "boards": list(seeds),
        "games": len(rows),
        "wins": wins,
        "contrasts": contrasts,
        "win_gate": win_gate,
        "mean_vp": {
            arm: sum(r["victory_points"] for r in rows if r["arm"] == arm) / (4 * len(seeds))
            for arm in ARMS
        },
        "action_kinds": {arm: dict(counts[arm]) for arm in ARMS},
    }


class _PublicActor:
    def __init__(self, policy, *, ranks=False):
        self.policy = policy
        self.ranks = ranks
        self.latencies = []
        self.changed = []
        self.hard_errors = []
        self.pending = {}
        self.last = None

    def eval(self):
        return self

    def modules(self):
        return ()

    def act(self, view, memory=None, *, deterministic=True):
        start = time.perf_counter()
        choice = self.policy.rank(view) if self.ranks else None
        action = choice.action if self.ranks else self.policy.act(view)
        self.latencies.append((time.perf_counter() - start) * 1000)
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("focal policy must select an exact current menu action")
        self.last = choice
        return action, memory

    def trace(self, step):
        before = step.before
        seat, turn = before.player_id, before.context.turn_number
        if seat in self.pending:
            pending_turn, traces = self.pending[seat]
            if pending_turn == turn:
                for trace in traces:
                    trace["executed_turn"].append(asdict(step.action))
            else:
                self.pending.pop(seat)
        if before.own_victory_points + 3 >= before.rules.victory_points:
            certain = [
                action
                for action in before.legal_actions
                if action.kind
                in ("BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "PLAY_KNIGHT_CARD")
                and successor_feature_values(before, action)["wins_now"]
            ]
            if certain and not any(step.action is action for action in certain):
                self.hard_errors.append(
                    {
                        "seat": seat,
                        "version": before.context.version,
                        "selected": asdict(step.action),
                        "certain_wins": [asdict(action) for action in certain],
                    }
                )
        prior = self.last
        if prior is None or prior.action is prior.raw_action:
            return
        if not any(prior.raw_action is legal for legal in before.legal_actions):
            raise ValueError("control root is not an exact current menu action")
        trace = {
            "before": observation_to_dict(before),
            "teacher": asdict(prior.action),
            "raw": asdict(prior.raw_action),
            "roots": [asdict(root) for root in prior.roots],
            "reason": prior.reason,
            "executed_turn": [asdict(step.action)],
        }
        self.changed.append(trace)
        self.pending.setdefault(seat, (turn, []))[1].append(trace)


def _play_board(job):
    seed, directory = job
    from colonist_rl.race_to_ten import RaceToTenPolicy

    rows, latencies = [], {}
    actor = _PublicActor(RaceToTenPolicy(), ranks=True)
    for arm in ARMS:
        policy = (
            actor
            if arm == "teacher"
            else (_PublicActor(PublicTurnPlannerPolicy()) if arm == "raw" else None)
        )
        result = evaluate_blocks(
            policy,
            board_seeds=[seed],
            candidate="graph" if policy else "heuristic",
            opponent_lineup=("heuristic",) * 3,
            no_offers=True,
            corrected_topology=True,
            on_candidate_step=actor.trace if arm == "teacher" else None,
        )
        rows.extend({"arm": arm, **row} for row in result["outcomes"])
        if policy:
            latencies[arm] = policy.latencies
    receipt = {
        "board": seed,
        "games": rows,
        "latencies_ms": latencies,
        "changed": actor.changed,
        "hard_errors": actor.hard_errors,
    }
    _write(Path(directory) / f"board-{seed}.json", receipt)
    return receipt


def _blind_sample(traces):
    def public_key(trace):
        return [trace["before"], sorted((_sha(trace["teacher"]), _sha(trace["raw"])))]

    # Equal allocation across teacher action families when supplied by the run.
    grouped = {}
    for trace in traces:
        grouped.setdefault(trace["teacher"]["kind"], []).append(trace)
    for group in grouped.values():
        group.sort(key=lambda trace: _sha(public_key(trace)))
    selected = []
    while len(selected) < 32 and any(grouped.values()):
        for group in grouped.values():
            if group and len(selected) < 32:
                selected.append(group.pop(0))
    selected.sort(key=lambda trace: _sha(public_key(trace)))
    packet, key = [], {}
    for i, trace in enumerate(selected):
        identifier = f"race-{i + 1:02}"
        digest = _sha(["order", public_key(trace), i])
        ordered = sorted(("teacher", "raw"), key=lambda name: _sha(trace[name]))
        order = ordered if int(digest, 16) % 2 else ordered[::-1]
        packet.append(
            {
                "case": identifier,
                "before": trace["before"],
                "A": trace[order[0]],
                "B": trace[order[1]],
            }
        )
        key[identifier] = {"teacher": "AB"[order.index("teacher")], "trace": trace}
    return packet, key


def run(role, out, workers, pilot):
    source = _source()
    if role == "confirmation":
        if pilot is None:
            raise ValueError("confirmation requires the accepted pilot result")
        prior = json.loads(pilot.read_bytes())
        if (
            prior.get("schema") != SCHEMA
            or prior.get("role") != "pilot"
            or prior.get("advanced") is not True
            or prior.get("games") != 144
            or prior.get("boards") != list(SEEDS["pilot"])
            or prior.get("source") != source
        ):
            raise ValueError("confirmation requires an accepted pilot with the exact frozen source")
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    seeds = SEEDS[role]
    _write(
        out / "intent.json",
        {
            "schema": SCHEMA,
            "role": role,
            "source": source,
            "boards": list(seeds),
            "workers": workers,
        },
    )
    games, changed, errors, latency = [], [], [], {arm: [] for arm in ARMS[:2]}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for board in pool.map(_play_board, [(seed, str(out)) for seed in seeds]):
            games.extend(board["games"])
            changed.extend(board["changed"])
            errors.extend({"board": board["board"], **error} for error in board["hard_errors"])
            for arm, values in board["latencies_ms"].items():
                latency[arm].extend(values)
            print(f"{role} board {board['board']} resolved {len(board['games'])} games", flush=True)
    if source != _source():
        raise RuntimeError("the frozen evaluator source changed during gameplay")
    summary = summarize(role, seeds, games)
    packet, key = _blind_sample(changed)
    _write(out / "blind-review.json", packet)
    _write(out / "review-key.json", key)
    summary.update(
        source=source,
        changed_roots=len(changed),
        changed_kinds=dict(
            Counter(f"{row['raw']['kind']} -> {row['teacher']['kind']}" for row in changed)
        ),
        hard_errors=errors,
        review_packet_sha256=_sha(packet),
        p95_ms={
            arm: sorted(values)[max(0, (95 * len(values) + 99) // 100 - 1)]
            for arm, values in latency.items()
        },
        elapsed_seconds=time.monotonic() - started,
    )
    _write(out / "pre-review.json", summary)
    print(
        json.dumps(
            {
                key: summary[key]
                for key in ("wins", "win_gate", "changed_roots", "p95_ms", "elapsed_seconds")
            }
        ),
        flush=True,
    )


def finalize(out, judgments):
    summary = json.loads((out / "pre-review.json").read_bytes())
    packet = json.loads((out / "blind-review.json").read_bytes())
    key = json.loads((out / "review-key.json").read_bytes())
    review = json.loads(judgments.read_bytes())
    labels = review["cases"]
    if (
        _sha(packet) != summary["review_packet_sha256"]
        or review["packet_sha256"] != summary["review_packet_sha256"]
        or set(labels) != set(key)
        or set(labels) != {row["case"] for row in packet}
    ):
        raise ValueError("review must cover every case in the exact blind packet")
    verdicts = Counter()
    for case, label in labels.items():
        if label["preference"] not in ("A", "B", "tie", "uncertain"):
            raise ValueError("unknown review preference")
        if label["severity"] not in ("none", "strategic_concern", "illegal", "missed_win"):
            raise ValueError("unknown review severity")
        if label["problem"] not in ("A", "B", "both", None) or not label["note"].strip():
            raise ValueError("invalid review judgment")
        teacher = key[case]["teacher"]
        if label["problem"] in (teacher, "both"):
            verdicts[label["severity"]] += 1
    summary.update(
        review_summary=dict(verdicts),
        review_sha256=hashlib.sha256(judgments.read_bytes()).hexdigest(),
        advanced=bool(
            summary["win_gate"]
            and not summary["hard_errors"]
            and not (verdicts["illegal"] or verdicts["missed_win"])
        ),
    )
    _write(out / "result.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    launch = subs.add_parser("run")
    launch.add_argument("--role", required=True, choices=SEEDS)
    launch.add_argument("--out", required=True, type=Path)
    launch.add_argument("--workers", default=3, type=int, choices=(1, 2, 3, 4))
    launch.add_argument("--pilot", type=Path)
    review = subs.add_parser("finalize")
    review.add_argument("--out", required=True, type=Path)
    review.add_argument("--judgments", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.role, args.out, args.workers, args.pilot)
    else:
        print(json.dumps(finalize(args.out, args.judgments), indent=2))


if __name__ == "__main__":
    main()
