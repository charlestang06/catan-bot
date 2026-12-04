"""Check new screen and confirmation layouts against each other and registered v8 studies."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "524225b9"
LANES = {"endgame": 811210, "midgame": 811220, "discard": 811230}


def hashes(obj):
    if isinstance(obj, list):
        for value in obj:
            yield from hashes(value)
    elif isinstance(obj, dict):
        if "layout" in obj and isinstance(obj["layout"], str) and len(obj["layout"]) == 64:
            yield obj["layout"]
        for value in obj.values():
            yield from hashes(value)


def audit():
    tree = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"], cwd=ROOT, text=True
    )
    paths = [p for p in tree.splitlines() if p.endswith(("/freeze.json", "/boards.json"))]
    prior = set()
    sources = {}
    for path in paths:
        doc = json.loads(subprocess.check_output(["git", "show", BASE + ":" + path], cwd=ROOT))
        layouts = set(hashes(doc))
        if layouts:
            sources[path] = len(layouts)
            prior.update(layouts)
    assert len(prior) >= 1000
    counts, seen = {}, set()
    for lane, domain in LANES.items():
        manifest = json.loads((HERE / lane / "freeze.json").read_bytes())
        stages = manifest.get("schedules", manifest.get("stages"))
        for name, slots in stages.items():
            ids = [s["layout"] for s in slots]
            panel_domain = domain + int(name != "screen")
            assert [s["board"] for s in slots] == [
                panel_domain * 1000 + i for i in range(len(slots))
            ]
            assert set(Counter((s["seat"], s["field"]) for s in slots).values()) == {
                len(slots) // 8
            }
            assert len(set(ids)) == len(ids) and not (set(ids) & (seen | prior))
            seen.update(ids)
            counts[lane + "/" + name] = len(slots)
    return {
        "baseline_commit": BASE,
        "registered_historical_layouts": len(prior),
        "sources": sources,
        "new_panels": counts,
        "new_unique_layouts_including_reserved": len(seen),
        "new_layouts_sha256": hashlib.sha256("".join(sorted(seen)).encode()).hexdigest(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "check"])
    args = parser.parse_args()
    result = audit()
    path = HERE / "layouts.json"
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(result["registered_historical_layouts"], result["new_panels"])
