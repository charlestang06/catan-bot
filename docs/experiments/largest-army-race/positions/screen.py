"""Register fresh layouts and capture the released planner's first eligible purchase."""

import argparse
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
DOMAIN = 998614
COUNT = 128


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


panel = load(STUDIES / "waiting-cost-pricer/extended/positions/study.py", "prior_wait_positions")
parent = panel.parent


def sources():
    prior = json.loads((panel.HERE / "freeze.json").read_bytes())
    assert panel.sources() == prior["sources"]
    return {
        "prior_freeze": panel.sha((panel.HERE / "freeze.json").read_bytes()),
        "screen": panel.sha(Path(__file__).read_bytes()),
        "protocol": panel.sha((HERE / "PROTOCOL.md").read_bytes()),
    }


def register():
    lock = HERE / "freeze.json"
    assert not lock.exists()
    arena = parent.arena
    env, layout = arena["corrected_game"](), arena["layout"]
    old = arena["previous_layouts"]()
    old.update(layout(env.reset(997431000 + i).board) for i in range(48))
    for manifest in sorted(STUDIES.rglob("freeze.json")):
        if not manifest.is_relative_to(HERE):
            old.update(panel.layout_fields(json.loads(manifest.read_bytes())))
    old.update(layout(env.reset(998612000 + i).board) for i in range(128))
    slots = []
    for i in range(COUNT):
        board, seat = DOMAIN * 1000 + i, i // 2 % 4
        slots.append(
            {
                "board": board,
                "seat": seat,
                "field": panel.FIELDS[i % 2],
                "chance": arena["_key"](board, DOMAIN, seat),
                "layout": layout(env.reset(board).board),
            }
        )
    layouts = {r["layout"] for r in slots}
    assert len(layouts) == COUNT and not (layouts & old)
    panel.dump(lock, {"sources": sources(), "excluded_layouts": len(old), "schedule": slots})
    print("Registered", COUNT, "positions", panel.sha(lock.read_bytes()), flush=True)


def capture(slot):
    with patch.object(panel, "DOMAIN", DOMAIN):
        return panel.capture(slot)


def screen(slot):
    return capture(slot)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "screen"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.phase == "lock":
        return register()
    lock = json.loads((HERE / "freeze.json").read_bytes())
    assert sources() == lock["sources"] and len(lock["schedule"]) == COUNT
    rows = panel.run_pool(screen, lock["schedule"], args.workers)
    for row, slot in zip(rows, lock["schedule"], strict=True):
        assert all(row[k] == v for k, v in slot.items())
        if "price" not in row:
            assert row["points"][row["winner"]] >= 10
    print("Captured", len(rows), panel.write_rows(HERE / "screen.jsonl.gz", rows), flush=True)


if __name__ == "__main__":
    main()
