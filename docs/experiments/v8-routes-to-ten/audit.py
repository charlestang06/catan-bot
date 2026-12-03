"""Verify physical-board independence and recompute the primary comparisons."""

import argparse
import gzip
import hashlib
import json
import math
import runpy
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "1b6089fc"
PANELS = {
    "finish": ("panels", "fresh", "holdout", "fresh-boards.jsonl.gz", ("previous", "extended")),
    "defense": ("stages", "screen", "confirmation", "screen-games.jsonl.gz", ("ports", "cards")),
    "midgame": (
        "schedule",
        "screen",
        "confirmation",
        "screen-games.jsonl.gz",
        ("fast", "terminal"),
    ),
    "discard": (None, "screen", "confirm", "screen-boards.jsonl.gz", ("adaptive",)),
    "deadline": (None, "screen", "holdout", "screen-boards.jsonl.gz", ("terminal", "deadline")),
}
FOLLOW_UP = {
    "funded_development_draw": (
        "defense",
        "defense/draw-freeze.json",
        "slots",
        32,
        ("draw-games.jsonl.gz", "cards"),
    ),
    "original_plenty_frequency": (
        "finish",
        "finish/prior-frequency-freeze.json",
        "schedule",
        128,
        ("prior-frequency-boards.jsonl.gz", "previous"),
    ),
    "fastest_two_point_replication": (
        "midgame",
        "midgame/fast-replication-freeze.json",
        "schedule",
        96,
        ("fast-replication-games.jsonl.gz", "fast"),
    ),
}


def schedules():
    old = runpy.run_path(str(HERE.parent / "v8-strategic-continuations/layouts.py"))["hashes"]
    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"], cwd=ROOT, text=True
    ).splitlines()
    previous = set()
    for path in paths:
        if path.endswith(("freeze.json", "/boards.json")):
            data = subprocess.check_output(["git", "show", BASE + ":" + path], cwd=ROOT)
            previous.update(old(json.loads(data)))
    seen = set()
    lanes = {}
    slots = {}
    for key, (field, screen, confirmation, _, _) in PANELS.items():
        table = json.loads((HERE / key / "freeze.json").read_bytes())
        if field:
            table = table[field]
        for stage in (screen, confirmation):
            group = table[stage]
            ids = {s["layout"] for s in group}
            assert len(ids) == len(group) and not ids & (previous | seen)
            assert set(Counter((s["seat"], s["field"]) for s in group).values()) == {
                len(group) // 8
            }
            seen |= ids
            lanes[key + "/" + stage] = len(ids)
        slots[key] = table[screen]
    supplemental = {}
    for key, (_, manifest, field, size, _) in FOLLOW_UP.items():
        group = json.loads((HERE / manifest).read_bytes())[field]
        ids = {s["layout"] for s in group}
        assert len(ids) == len(group) == size and not ids & (seen | previous)
        cells = Counter((s["seat"], s["field"]) for s in group)
        assert len(cells) == 8 and set(cells.values()) == {size // 8}
        seen.update(ids)
        supplemental[key] = size
    return {
        "registered_layouts_at_baseline": len(previous),
        "registered_new_layouts_including_reserves": len(seen),
        "primary_screen_boards": sum(len(s) for s in slots.values()),
        "additional_independent_boards": supplemental,
        "per_stage": lanes,
    }, slots


def compare(rows, lane, arm):
    out = {}
    for f in ("all", "peers", "mixed"):
        group = [r for r in rows if f in ("all", r["field"])]
        board_differences = {}
        stock_wins = new_wins = changed = gains = losses = 0
        for r in group:
            old = r["stock"]
            new = (r["arms"] if lane == "defense" else r)[arm]
            for obj in (old, new):
                assert len(obj["points"]) == 4 and obj["points"][obj["winner"]] >= 10
            if old["trace"] == new["trace"]:
                assert [old[k] for k in ("winner", "turn", "points")] == [
                    new[k] for k in ("winner", "turn", "points")
                ]
            a = int(old["winner"] == r["seat"])
            b = int(new["winner"] == r["seat"])
            stock_wins += a
            new_wins += b
            gains += b > a
            losses += a > b
            changed += new["trace"] != old["trace"]
            board_differences.setdefault((r["field"], r["seat"]), []).append(b - a)
        n = len(group)
        rng = np.random.default_rng(811299)
        boot = (
            sum(rng.choice(ds, (16000, len(ds))).sum(axis=1) for ds in board_differences.values())
            / n
        )
        out[f] = {
            "boards": n,
            "stock_wins": stock_wins,
            "challenger_wins": new_wins,
            "changed_traces": changed,
            "gained": gains,
            "lost": losses,
            "delta_pp": 100 * (gains - losses) / n,
            "interval95_pp": (100 * np.quantile(boot, [0.025, 0.975])).tolist(),
            "paired_one_sided_p": sum(
                math.comb(gains + losses, j) for j in range(gains, gains + losses + 1)
            )
            / 2 ** (gains + losses),
        }
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["layouts", "run", "check"])
    args = p.parse_args()
    layouts, slots = schedules()
    if args.mode == "layouts":
        print(layouts)
        return
    result = {"layouts": layouts, "comparisons": {}, "journals": {}}
    played = []
    for lane, (_, _, _, file, arms) in PANELS.items():
        raw = gzip.decompress((HERE / lane / file).read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
        assert all(all(r[k] == s[k] for k in s) for r, s in zip(rows, slots[lane], strict=True))
        played.extend(rows)
        result["journals"][lane] = hashlib.sha256(raw).hexdigest()
        for arm in arms:
            result["comparisons"][lane + "/" + arm] = compare(rows, lane, arm)
    result["follow_up"] = {}
    for key, (lane, manifest, field, _, (file, arm)) in FOLLOW_UP.items():
        raw = gzip.decompress((HERE / lane / file).read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
        assigned = json.loads((HERE / manifest).read_bytes())[field]
        assert all(
            all(r[k] == v for k, v in s.items()) for r, s in zip(rows, assigned, strict=True)
        )
        played.extend(rows)
        result["journals"][key] = hashlib.sha256(raw).hexdigest()
        result["follow_up"][key] = compare(rows, lane, arm)
    assert len({r["layout"] for r in played}) == len(played)
    result["release_on_fresh_boards"] = {}
    for field in ("peers", "mixed"):
        group = [r for r in played if r["field"] == field]
        result["release_on_fresh_boards"][field] = {
            "boards": len(group),
            "stock_wins": sum(r["stock"]["winner"] == r["seat"] for r in group),
        }
    required = HERE / "primary-scoreboard.json"
    if args.mode == "run":
        required.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(required.read_bytes())
    print(
        {
            k: [
                c["all"]["stock_wins"],
                c["all"]["challenger_wins"],
                c["all"]["gained"],
                c["all"]["lost"],
            ]
            for k, c in result["comparisons"].items()
        }
    )


if __name__ == "__main__":
    main()
