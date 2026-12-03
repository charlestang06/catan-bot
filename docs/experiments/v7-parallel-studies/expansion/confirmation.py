"""Run the 240 fresh paired boards in CONFIRMATION-PROTOCOL.md with the frozen selector."""

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import numpy as np
import run
from analyze import compare

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match

DOMAIN = 927592
START = 927592000
BOARDS = range(START, START + 240)
TABLES = ("hybrid", "peer", "mixed")
JOURNAL = run.HERE / "confirmation-games.jsonl.gz"


def setup_confirmation(board):
    i = board - START
    seat, table = (i // 3) % 4, TABLES[i % 3]
    driver = new_match(board, seat, "heuristics" if table == "peer" else table)
    if table == "peer":
        driver.policies = {p: PlannerPolicy(funding=False) for p in driver.policies}
        assert {p.identity for p in driver.policies.values()} == {"public-planner-v5"}
    actor = PlannerPolicy()
    assert actor.identity == "public-planner-v7"
    return (
        driver,
        actor,
        ChanceTape(_key(board, DOMAIN, seat), driver, reuse_observations=True),
        seat,
        table,
    )


def play_one(board):
    with patch.object(run, "setup", setup_confirmation):
        return run.run_board(("validation", board))


def summary(pairs):
    counts = compare(pairs)
    diff = counts["gained"] - counts["lost"]
    flips = counts["gained"] + counts["lost"]
    smaller = min(counts["gained"], counts["lost"])
    sign = min(1.0, 2 * sum(math.comb(flips, i) for i in range(smaller + 1)) / (2**flips))
    return {
        **counts,
        "difference_pp": 100 * diff / len(pairs),
        "exact_two_sided_p": sign,
        "capped_vp_v7": sum(min(10, a["scores"][a["seat"]]) for a, b in pairs) / len(pairs),
        "capped_vp_candidate": sum(min(10, b["scores"][b["seat"]]) for a, b in pairs) / len(pairs),
        "eligible_v7": sum(a["eligible"] for a, b in pairs),
        "eligible_candidate": sum(b["eligible"] for a, b in pairs),
        "changes": sum(len(b["changes"]) for a, b in pairs),
        "affected_games": sum(bool(b["changes"]) for a, b in pairs),
        "changed_choices": dict(
            Counter(
                f"{before['kind']} to {after['kind']}"
                for _, run_ in pairs
                for _, before, after in run_["changes"]
            )
        ),
    }


def score():
    with gzip.open(JOURNAL, "rt") as stream:
        rows = list(map(json.loads, stream))
    assert [r["board"] for r in rows] == list(BOARDS)
    pairs = [(row["v7"], row["candidate"]) for row in rows]
    assert set(Counter((a["seat"], a["table"]) for a, b in pairs).values()) == {20}
    rng = np.random.default_rng(927593)
    by_table = {}
    samples = []
    for table in TABLES:
        table_pairs = [(a, b) for a, b in pairs if a["table"] == table]
        assert len(table_pairs) == 80
        d = [int(b["wins"]) - int(a["wins"]) for a, b in table_pairs]
        part = rng.choice(d, size=(20000, len(d)), replace=True).mean(axis=1)
        by_table[table] = {
            **summary(table_pairs),
            "boot95_pp": (100 * np.quantile(part, [0.025, 0.975])).tolist(),
        }
        samples.append(part)
    combined = np.array(samples).mean(axis=0)
    result = {
        **summary(pairs),
        "by_table": by_table,
        "boot95_pp": (100 * np.quantile(combined, [0.025, 0.975])).tolist(),
        "complete_games": 2 * len(rows),
        "journal_sha256": hashlib.sha256(JOURNAL.read_bytes()).hexdigest(),
    }
    (run.HERE / "confirmation.json").write_text(json.dumps(result, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    if args.score_only:
        score()
        return
    primary = json.loads((run.HERE / "freeze.json").read_text())
    for name in ("PROTOCOL.md", "projects.py", "run.py"):
        assert hashlib.sha256((run.HERE / name).read_bytes()).hexdigest() == primary[name]
    assert verify_engine_installation() == primary["engine"]
    freeze = {
        name: hashlib.sha256((run.HERE / name).read_bytes()).hexdigest()
        for name in ("freeze.json", "confirmation.py", "CONFIRMATION-PROTOCOL.md")
    }
    (run.HERE / "confirmation-freeze.json").write_text(json.dumps(freeze, indent=2) + "\n")
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        JOURNAL.open("wb") as stream,
    ):
        for i, row in enumerate(pool.map(play_one, BOARDS)):
            assert row["board"] == START + i
            stream.write(gzip.compress(run.dump(row) + b"\n", mtime=0))
            stream.flush()
            if (i + 1) % 24 == 0:
                print(f"confirmation {i + 1}/240", flush=True)
    score()


if __name__ == "__main__":
    main()
