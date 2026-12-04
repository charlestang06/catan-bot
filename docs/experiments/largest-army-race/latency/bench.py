"""Compare complete public quote calls on each of the 31 previously replayed purchases."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import platform
import sys
from dataclasses import asdict
from pathlib import Path
from random import Random
from statistics import median, quantiles
from time import perf_counter_ns, process_time_ns

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.waiting_cost import price_waiting_cost
from tools.fast_paired_study import _configure_worker

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
ROOT = STUDY.parents[2]
ARCHIVE = STUDY.parent / "waiting-cost-pricer/extended/positions"
SELECTION = ARCHIVE / "selection.json"
SCREEN = ARCHIVE / "screen.jsonl.gz"
CANDIDATE = STUDY / "candidate.py"
RELEASED = ROOT / "src/colonist_rl/planner/waiting_cost.py"
OUTPUT = HERE / "results.json"
EXAMPLES = (997786082, 997786259)
REPEATS = 4
SEED = 993701


def sourced():
    files = (Path(__file__), CANDIDATE, RELEASED, SELECTION, SCREEN)
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def load_candidate():
    spec = importlib.util.spec_from_file_location("largest_army_pricing", CANDIDATE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.price_army_race


def describe(values):
    return {
        "median_ms": median(values),
        "p95_ms": quantiles(values, n=100, method="inclusive")[94],
    }


def summarize(rows, use_race):
    select = rows if use_race is None else [r for r in rows if r["evaluated"] == use_race]
    if not select:
        return {"positions": 0}
    result = {"positions": len(select), "pairs": len(select) * REPEATS}
    for clock in ("cpu_ms", "wall_ms"):
        result[clock] = {}
        for policy in ("released", "candidate", "extra"):
            per_board = []
            for r in select:
                values = [
                    (pair["candidate"][clock] - pair["released"][clock])
                    if policy == "extra"
                    else pair[policy][clock]
                    for pair in r["pairs"]
                ]
                per_board.append(median(values))
            result[clock][policy] = describe(per_board)
    return result


def benchmark():
    _configure_worker()
    candidate = load_candidate()
    choices = json.loads(SELECTION.read_bytes())["selected"]
    raw = gzip.decompress(SCREEN.read_bytes())
    assert hashlib.sha256(raw).hexdigest() == json.loads(SELECTION.read_bytes())["screen_sha256"]
    screen = {s["board"]: s for s in map(json.loads, raw.splitlines())}
    states = {}
    for chosen in choices:
        s = screen[chosen["board"]]
        view = view_from_dict(s["observation"])
        states[s["board"]] = (view, s["target"])
    assert len(states) == 31
    funcs = {"released": price_waiting_cost, "candidate": candidate}
    rng = Random(SEED)
    roots = {}
    examples = {}
    warm = {}
    for board, (view, target) in states.items():
        # Caches of board geometry should be warm for both policies before timing.
        warm[board] = {k: fn(view, target) for k, fn in funcs.items()}
        assert json.loads(json.dumps(asdict(warm[board]["released"]))) == screen[board]["price"]
        roots[board] = {
            "board": board,
            "target": target,
            "evaluated": warm[board]["candidate"].evaluated,
            "pairs": [],
            "first": rng.randrange(2),
        }
        if board in EXAMPLES:
            examples[board] = {k: asdict(q) for k, q in warm[board].items()}
    for rep in range(REPEATS):
        boards = list(roots)
        rng.shuffle(boards)
        for board in boards:
            row = roots[board]
            view, target = states[board]
            arms = list(funcs)
            if (row["first"] + rep) % 2:
                arms.reverse()
            pair = {"order": arms}
            for arm in arms:
                fn = funcs[arm]
                wall, cpu = perf_counter_ns(), process_time_ns()
                quote = fn(view, target)
                elapsed_cpu = process_time_ns() - cpu
                elapsed_wall = perf_counter_ns() - wall
                assert quote == warm[board][arm]
                pair[arm] = {"cpu_ms": elapsed_cpu / 1e6, "wall_ms": elapsed_wall / 1e6}
            row["pairs"].append(pair)
        print("Completed paired pass", rep + 1, flush=True)
    return list(roots.values()), examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("time", "verify"))
    args = parser.parse_args()
    sources = sourced()
    if args.phase == "time":
        rows, examples = benchmark()
        output = {
            "sources": sources,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "reps_per_board": REPEATS,
            "poses": len(rows),
            "examples": examples,
            "data": rows,
        }
    else:
        output = json.loads(OUTPUT.read_bytes())
        assert output["sources"] == sources
        rows = output["data"]
    assert len(rows) == len({r["board"] for r in rows}) == 31
    for r in rows:
        assert sorted(p["order"][0] for p in r["pairs"]) == ["candidate"] * 2 + ["released"] * 2
        assert all(
            p[a][clock] > 0
            for p in r["pairs"]
            for a in ("released", "candidate")
            for clock in ("cpu_ms", "wall_ms")
        )
    summary = {
        name: summarize(rows, mask)
        for name, mask in (("all", None), ("race", True), ("fallback", False))
    }
    if args.phase == "time":
        output["summary"] = summary
        OUTPUT.write_text(json.dumps(output, indent=2) + "\n")
    else:
        assert output["summary"] == summary
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
