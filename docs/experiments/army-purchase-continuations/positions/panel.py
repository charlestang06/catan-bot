"""Register new purchase positions, preserving the previously verified stock game runner."""

import argparse
import importlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
PREVIOUS = STUDIES / "largest-army-race/positions"
sys.path.insert(0, str(PREVIOUS))
prior = importlib.import_module("forks")
prior_score = importlib.import_module("score")
sys.path.remove(str(PREVIOUS))
forks = prior.panel
parent = forks.parent
DOMAIN, COUNT = 998733, 128


def sources():
    prior_lock = PREVIOUS / "freeze.json"
    assert prior.screen.sources() == json.loads(prior_lock.read_bytes())["sources"]
    return {
        str(p.relative_to(STUDIES)): forks.sha(p.read_bytes())
        for p in (Path(__file__), HERE / "PROTOCOL.md", prior_lock, PREVIOUS / "screen.py")
    }


def lock():
    path = HERE / "freeze.json"
    assert not path.exists()
    arena = parent.arena
    env, layout = arena["corrected_game"](), arena["layout"]
    old = arena["previous_layouts"]()
    for manifest in sorted(STUDIES.rglob("freeze.json")) + sorted(STUDIES.rglob("schedule.json")):
        if not manifest.is_relative_to(HERE):
            old.update(forks.layout_fields(json.loads(manifest.read_bytes())))
    old.update(layout(env.reset(997431000 + i).board) for i in range(48))
    old.update(layout(env.reset(998731000 + i).board) for i in range(128))
    old.update(layout(env.reset(998735000 + i).board) for i in range(96))
    slots = []
    for i in range(COUNT):
        board, seat = DOMAIN * 1000 + i, i // 2 % 4
        slots.append(
            {
                "board": board,
                "seat": seat,
                "field": forks.FIELDS[i % 2],
                "layout": layout(env.reset(board).board),
                "chance": arena["_key"](board, DOMAIN, seat),
            }
        )
    layouts = {s["layout"] for s in slots}
    assert len(layouts) == COUNT and not (layouts & old)
    forks.dump(path, {"sources": sources(), "excluded_layouts": len(old), "schedule": slots})
    print("Registered", COUNT, "assignments", forks.sha(path.read_bytes()), flush=True)


def capture(slot):
    with patch.object(forks, "DOMAIN", DOMAIN):
        return forks.capture(slot)


def screen(slot):
    return capture(slot)[0]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("lock", "screen"))
    cli.add_argument("--workers", type=int, default=3)
    args = cli.parse_args()
    if args.phase == "lock":
        return lock()
    identity = json.loads((HERE / "freeze.json").read_bytes())
    assert identity["sources"] == sources()
    slots = identity["schedule"]
    data = forks.run_pool(screen, slots, args.workers)
    for row, slot in zip(data, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        if "price" not in row:
            assert row["points"][row["winner"]] >= 10
    print("Captured", len(data), forks.write_rows(HERE / "screen.jsonl.gz", data), flush=True)


if __name__ == "__main__":
    main()
