"""Compare frozen forecast interventions with stock v8 on matched complete games."""

import argparse
import gzip
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

import numpy as np
from capture import ARENA, FIRST, HERE
from controls import REPLICATION
from policy import ARMS, ForecastPlanner, LearnedForecast

from colonist_rl.engine_identity import verify_engine_installation
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest


@cache
def learned():
    return LearnedForecast()


def play(job):
    slot, baseline, arm, folder = job
    path = folder / f"{arm}.{slot['board']}.json"
    if path.exists():
        return json.loads(path.read_bytes())
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: ForecastPlanner(learned(), arm)
    with patch.dict(sys.modules, {"candidate": shim}):
        game, _ = ARENA["run_game"](slot, "challenger")
    changed = baseline["stock_trace"] != game["trace"]
    assert changed == bool(game["decisions"])
    if not changed:
        assert (game["winner"] - slot["seat"]) % 4 == baseline["final_class"]
    row = {
        **slot,
        "arm": arm,
        "stock_winner": (slot["seat"] + baseline["final_class"]) % 4,
        "variant_winner": game["winner"],
        "turns": game["turn"],
        "stock_trace": baseline["stock_trace"],
        "variant_trace": game["trace"],
        "decisions": game["decisions"],
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(ARENA["encode"](row))
    tmp.replace(path)
    return row


def summarize(rows):
    reports = {}
    for field in ("all", *ARENA["FIELDS"]):
        group = [r for r in rows if field in ("all", r["field"])]
        groups = {}
        stock = variant = gained = lost = 0
        interventions = Counter()
        for r in group:
            a, b = (int(r[k] == r["seat"]) for k in ("stock_winner", "variant_winner"))
            stock += a
            variant += b
            gained += b > a
            lost += a > b
            groups.setdefault((r["field"], r["seat"]), []).append(b - a)
            interventions.update(d["kind"] for d in r["decisions"])
        n = len(group)
        rng = np.random.default_rng(4192)
        draws = np.zeros(20000)
        for pairs in groups.values():
            draws += rng.choice(pairs, (len(draws), len(pairs))).sum(1)
        reports[field] = {
            "boards": n,
            "stock_wins": stock,
            "variant_wins": variant,
            "gained": gained,
            "lost": lost,
            "delta_pp": 100 * (variant - stock) / n,
            "ci95_pp": (np.quantile(draws, [0.025, 0.975]) * 100 / n).tolist(),
            "changed_games": sum(bool(r["decisions"]) for r in group),
            "interventions": dict(interventions),
        }
    return reports


def board_ids(stage):
    if stage == "screen":
        return range(FIRST + 1664, FIRST + 1728)
    if stage == "replication":
        return REPLICATION
    if stage in ("confirmation", "opening-only"):
        return range(FIRST + 1792, FIRST + 2048)
    raise ValueError(stage)


def run(stage, slots, arms, folder, workers):
    ids = board_ids(stage)
    assert len({slots[i]["layout"] for i in ids}) == len(ids)
    jobs = []
    for i in ids:
        board = slots[i]
        public = {k: board[k] for k in ("board", "chance", "layout", "field", "seat")}
        for arm in arms:
            jobs.append(
                (public, {k: board[k] for k in ("stock_trace", "final_class")}, arm, folder)
            )
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        rows = []
        for row in pool.map(play, jobs):
            rows.append(row)
            if len(rows) % 64 == 0:
                print(stage, len(rows), "/", len(jobs), flush=True)
    (HERE / f"{stage}-games.jsonl.gz").write_bytes(
        gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0)
    )
    return {arm: summarize([r for r in rows if r["arm"] == arm]) for arm in arms}


def combined_summary():
    rows = []
    for stage in ("confirmation", "replication"):
        with gzip.open(HERE / f"{stage}-games.jsonl.gz") as journal:
            rows.extend(map(json.loads, journal))
    assert len(rows) == len({r["layout"] for r in rows}) == 768
    return summarize(rows)


def marginal_robber():
    with (
        gzip.open(HERE / "confirmation-games.jsonl.gz") as combined,
        gzip.open(HERE / "opening-only-games.jsonl.gz") as opening,
    ):
        compared = []
        for a, b in zip(map(json.loads, combined), map(json.loads, opening), strict=True):
            assert (a["layout"], a["stock_trace"]) == (b["layout"], b["stock_trace"])
            compared.append({**a, "stock_winner": b["variant_winner"]})
    return {
        field: {k: values[k] for k in ("boards", "gained", "lost", "delta_pp", "ci95_pp")}
        for field, values in summarize(compared).items()
    }


def verify(slots, digests):
    selection = json.loads((HERE / "selection.json").read_bytes())
    result = json.loads((HERE / "tournament.json").read_bytes())
    assert digests == selection["sha256"]
    best = selection["selected"]
    assert best == max(ARMS, key=lambda arm: selection["screen"][arm]["all"]["variant_wins"])
    assert best == result["selected"]
    cases = [("screen", arm, selection["screen"][arm]) for arm in ARMS]
    cases.append(("confirmation", best, result["confirmation"]))
    cases.append(("replication", best, result["replication"]))
    if best != "robber":
        cases.append(("opening-only", best + "_only", result["opening_only_vs_stock"]))
    for stage, arm, expected in cases:
        with gzip.open(HERE / f"{stage}-games.jsonl.gz") as f:
            rows = [r for r in map(json.loads, f) if r["arm"] == arm]
        assert [r["board"] for r in rows] == list(board_ids(stage))
        assert summarize(rows) == expected
        for row in rows:
            original = slots[row["board"]]
            assert all(
                row[k] == original[k] for k in ("layout", "field", "seat", "chance", "stock_trace")
            )
            assert (row["stock_winner"] - row["seat"]) % 4 == original["final_class"]
            assert (row["stock_trace"] != row["variant_trace"]) == bool(row["decisions"])
        if stage == "confirmation":
            # Replay both fields from their seeds, including one full stock control per field.
            with TemporaryDirectory() as directory:
                for row in rows[:2]:
                    slot = {k: row[k] for k in ("board", "layout", "seat", "field", "chance")}
                    shim = ModuleType("candidate")
                    shim.ExpansionChoicePlanner = None
                    with patch.dict(sys.modules, {"candidate": shim}):
                        stock, _ = ARENA["run_game"](slot, "stock")
                    assert (
                        stock["trace"] == row["stock_trace"]
                        and stock["winner"] == row["stock_winner"]
                    )
                    assert play((slot, slots[row["board"]], arm, Path(directory))) == row
    if best != "robber":
        assert marginal_robber() == result["adding_robber_to_opening"]
    assert combined_summary() == result["combined"]
    print("Reproduced all tournament summaries and four full game traces", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=Path("tournament"))
    p.add_argument("--verify", action="store_true")
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    digests = {
        f: hashlib.sha256((HERE / f).read_bytes()).hexdigest()
        for f in (
            "expanded.pt",
            "opening.json",
            "controls.py",
            "replication-controls.jsonl.gz",
            "opening.py",
            "policy.py",
            "capture.py",
            "train.py",
            "tournament.py",
            "games.jsonl.gz",
            "PROTOCOL.md",
        )
    }
    digests["simulator_and_tools"] = _source_digest()
    digests["engine_commit"] = verify_engine_installation()["commit"]
    slots, layouts = {}, set()
    with gzip.open(HERE / "games.jsonl.gz") as records:
        for row in map(json.loads, records):
            layouts.add(row["layout"])
            if row["board"] >= FIRST + 1664:
                slots[row["board"]] = {k: v for k, v in row.items() if k != "ends"}
    assert len(layouts) == 2560
    with gzip.open(HERE / "replication-controls.jsonl.gz") as controls:
        for board, row in zip(REPLICATION, map(json.loads, controls), strict=True):
            assert row["board"] == board and row["layout"] not in layouts
            layouts.add(row["layout"])
            slots[board] = row
    if args.verify:
        verify(slots, digests)
        return
    args.folder.mkdir(exist_ok=True, parents=True)
    freeze = args.folder / "freeze.json"
    if freeze.exists():
        assert json.loads(freeze.read_bytes()) == digests, "journals belong to a different freeze"
    else:
        freeze.write_text(json.dumps(digests, indent=2) + "\n")
    screen = run("screen", slots, ARMS, args.folder, args.workers)
    best = max(ARMS, key=lambda arm: screen[arm]["all"]["variant_wins"])
    print("screen", json.dumps(screen), "selected", best, flush=True)
    selection = {"screen": screen, "selected": best, "sha256": digests}
    (HERE / "selection.json").write_text(json.dumps(selection, indent=2) + "\n")
    confirmation = run("confirmation", slots, [best], args.folder, args.workers)
    replication = run("replication", slots, [best], args.folder, args.workers)
    report = {
        "selected": best,
        "confirmation": confirmation[best],
        "replication": replication[best],
        "combined": combined_summary(),
    }
    if best != "robber":
        opening_arm = best + "_only"
        ablated = run("opening-only", slots, [opening_arm], args.folder, args.workers)
        report["opening_only_vs_stock"] = ablated[opening_arm]
        report["adding_robber_to_opening"] = marginal_robber()
    (HERE / "tournament.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
