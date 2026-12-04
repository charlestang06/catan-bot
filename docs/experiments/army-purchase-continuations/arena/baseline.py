"""Freeze the prospective full-board schedule and collect three blinded controls."""

import argparse
import gzip
import importlib.util
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
ROOT = STUDIES.parents[1]
PRIOR = STUDIES / "largest-army-race"
SOURCE_REVISION = "262e7104923665f471d9c90c81bacb340b47218d"
DOMAIN, COUNT = 998731, 128
spec = importlib.util.spec_from_file_location("original_army_arena", PRIOR / "arena/baseline.py")
original = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = original
spec.loader.exec_module(original)
arena, old = original.arena, original.old
encode, sha, dump = original.encode, original.sha, original.dump
previous_army = original.load("four_turn_army_control", PRIOR / "candidate.py")


def identities():
    assert previous_army.ArmyRacePlanner
    prior = json.loads((PRIOR / "candidate-lock.json").read_bytes())
    assert sha((PRIOR / "candidate.py").read_bytes()) == prior["candidate.py"]
    original.schedule()
    return {
        "runner": sha(Path(__file__).read_bytes()),
        "protocol": sha((HERE / "PROTOCOL.md").read_bytes()),
        "previous_arena_collector": sha((PRIOR / "arena/baseline.py").read_bytes()),
        "previous_candidate": prior["candidate.py"],
        "previous_game_lock": sha((PRIOR / "arena/freeze.json").read_bytes()),
    }


def register():
    path = HERE / "schedule.json"
    if path.exists():
        raise FileExistsError(path)
    files = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", SOURCE_REVISION, "docs/experiments"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    seen = arena.previous_layouts()
    sources = {}
    for name in files:
        if name.endswith(("/freeze.json", "/schedule.json", "/boards.json", "/layouts.json")):
            raw = subprocess.check_output(["git", "show", SOURCE_REVISION + ":" + name], cwd=ROOT)
            layouts = set(original.historical_layouts(json.loads(raw)))
            if layouts:
                seen.update(layouts)
                sources[name] = len(layouts)
    env = old.corrected_game()
    for first, n in ((997431000, 48), (999243000, 128)):
        seen.update(arena.layout(env.reset(first + i).board) for i in range(n))
    slots = []
    for i in range(COUNT):
        board, seat = DOMAIN * 1000 + i, i // 2 % 4
        slots.append(
            {
                "board": board,
                "seat": seat,
                "field": arena.FIELDS[i % 2],
                "chance": arena._key(board, DOMAIN, seat),
                "layout": arena.layout(env.reset(board).board),
            }
        )
    layouts = {r["layout"] for r in slots}
    assert len(layouts) == COUNT and not (layouts & seen)
    parallel = {
        first: [arena.layout(env.reset(first + i).board) for i in range(n)]
        for first, n in ((998733000, 128), (998735000, 96))
    }
    all_fresh = [*layouts, *parallel[998733000], *parallel[998735000]]
    assert len(set(all_fresh)) == len(all_fresh) and not (set(all_fresh) & seen)
    dump(
        path,
        {
            "sources": identities(),
            "revision": SOURCE_REVISION,
            "excluded_layouts": len(seen),
            "historical_manifests": sources,
            "schedule": slots,
            "disjoint_parallel_layout_digests": {
                first: sha(encode(group)) for first, group in parallel.items()
            },
        },
    )
    print(
        "Registered",
        len(slots),
        "boards,",
        len(seen),
        "earlier layouts,",
        sha(path.read_bytes()),
        flush=True,
    )


def policies():
    return {
        "stock": None,
        "priced": original.PlannerPolicy(waiting_cost=True),
        "army": previous_army.ArmyRacePlanner(),
    }


def save(work, name, result):
    dest = work / name
    temporary = dest.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(encode(result), compresslevel=2, mtime=0))
    temporary.replace(dest)


def read(work, name):
    return json.loads(gzip.decompress((work / name).read_bytes()))


def controls(slot, work):
    games = {name: original.play(slot, policy) for name, policy in policies().items()}
    stock = games["stock"]
    for name in ("priced", "army"):
        game, events, decision = games[name]
        old.validate_intervention(stock[1], events, decision)
        assert stock[0]["deck"] == game["deck"]
    save(work, f"{slot['board']}-controls.json.gz", {"slot": slot, "games": games})
    return slot["board"]


def schedule():
    data = json.loads((HERE / "schedule.json").read_bytes())
    assert data["sources"] == identities()
    return data["schedule"]


def run_workers(task, slots, workers, work):
    work.mkdir(exist_ok=True, parents=True)
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        for i, _ in enumerate(pool.map(partial(task, work=work), slots), 1):
            if i % 16 == 0 or i == len(slots):
                print("Completed", i, "of", len(slots), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("register", "collect"))
    cli.add_argument("--workers", type=int, default=4)
    cli.add_argument("--work", type=Path)
    args = cli.parse_args()
    if args.mode == "register":
        register()
    else:
        if not args.work:
            cli.error("collect requires --work")
        run_workers(controls, schedule(), args.workers, args.work)
