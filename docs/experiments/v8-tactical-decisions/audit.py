"""Recompute experiment outcomes and verify independent physical layouts."""

import argparse
import gzip
import hashlib
import io
import json
import re
import runpy
import subprocess
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "262e7104"
COMPARE = runpy.run_path(str(HERE.parent / "v8-routes-to-ten/audit.py"))["compare"]
LAYOUT_FIELD = re.compile(rb'"layout"\s*:\s*"([0-9a-f]{64})"')
PANELS = {
    "roads": ("roads", "freeze.json", "schedule", "", ("roads",), 811300, 811301),
    "monopoly": ("monopoly", "freeze.json", "schedule", "", ("payout",), 811310, 811311),
    "robber": ("robber", "freeze.json", "stages", "", ("uniform", "belief"), 811320, 811321),
    "completed_funding": (
        "roads",
        "funding-freeze.json",
        "schedule",
        "funding-",
        ("roads",),
        811303,
        811304,
    ),
}


def prior_layouts():
    names = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"], cwd=ROOT, text=True
    ).splitlines()
    names = [n for n in names if n.endswith((".json", ".jsonl", ".json.gz", ".jsonl.gz"))]
    batch = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=ROOT,
        check=True,
        input="".join(f"{BASE}:{n}\n" for n in names).encode(),
        stdout=subprocess.PIPE,
    )
    objects = io.BytesIO(batch.stdout)
    layouts = set()
    for n in names:
        _, objtype, size = objects.readline().split()
        assert objtype == b"blob"
        data = objects.read(int(size))
        assert objects.read(1) == b"\n"
        if n.endswith(".gz"):
            data = gzip.decompress(data)
        # Large action journals repeat the layout at many nested decisions.
        layouts.update(value.decode("ascii") for value in LAYOUT_FIELD.findall(data))
    return layouts


def verify_slots(slots, domain):
    n = len(slots)
    assert [s["board"] for s in slots] == list(range(domain * 1000, domain * 1000 + n))
    assert len({s["chance"] for s in slots}) == n
    assert Counter((s["field"], s["seat"]) for s in slots) == {
        (field, seat): n // 8 for field in ("peers", "mixed") for seat in range(4)
    }
    assert len({s["layout"] for s in slots}) == n


def audit_layouts():
    previous = prior_layouts()
    seen = set()
    schedules = {}

    def register(name, group, domain):
        verify_slots(group, domain)
        ids = {r["layout"] for r in group}
        assert not ids & (seen | previous), name
        seen.update(ids)
        schedules[name] = group

    for name, (lane, file, field, _, _, domain, reserve) in PANELS.items():
        schedule = json.loads((HERE / lane / file).read_bytes())[field]
        stage = "independent" if name == "completed_funding" else "screen"
        register(name + "/" + stage, schedule[stage], domain)
        register(name + "/confirmation", schedule["confirmation"], reserve)
        if name == "completed_funding":
            assert schedule["shared"] == schedules["roads/screen"]
            schedules[name + "/shared"] = schedule["shared"]
    register(
        "affordability",
        json.loads((HERE / "affordability/freeze.json").read_bytes())["schedule"],
        811330,
    )
    assert len({r["chance"] for a in schedules.values() for r in a}) == len(seen)
    return {
        "baseline": BASE,
        "distinct_layout_hashes_in_prior_published_experiments": len(previous),
        "unique_new_assignments_including_reserves": len(seen),
        "distinct_new_layouts_sha256": hashlib.sha256("".join(sorted(seen)).encode()).hexdigest(),
        "schedule_counts": {k: len(v) for k, v in schedules.items()},
    }, schedules


def assigned_rows(path, slots):
    raw = gzip.decompress(path.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    assert all(all(r[k] == v for k, v in s.items()) for r, s in zip(rows, slots, strict=True))
    return rows, hashlib.sha256(raw).hexdigest()


def aggregate():
    result, schedules = audit_layouts()
    result.update(comparisons={}, journals={})
    stock = {}
    fields = {}
    qualified = {}
    for key, slots in schedules.items():
        if key == "affordability":
            diagnostic, sha = assigned_rows(HERE / "affordability/boards.jsonl.gz", slots)
            result["stock_diagnostic_boards"] = len(diagnostic)
            result["journals"][key] = sha
            continue
        name, stage = key.split("/")
        lane, _, _, prefix, arms, _, _ = PANELS[name]
        file = HERE / lane / (prefix + stage + "-games.jsonl.gz")
        if stage == "confirmation":
            assert file.exists() == bool(qualified[name]), (name, "confirmation", qualified[name])
            if not file.exists():
                continue
        rows, sha = assigned_rows(file, slots)
        result["journals"][key] = sha
        for r in rows:
            old = {k: r["stock"][k] for k in ("winner", "turn", "points", "trace")}
            if r["layout"] in stock:
                assert (
                    stock[r["layout"]] == old and name == "completed_funding" and stage == "shared"
                )
            else:
                stock[r["layout"]] = old
                fields[r["layout"]] = (r["field"], r["seat"])
        for arm in arms:
            if lane == "robber" and not all(arm in r["arms"] for r in rows):
                assert stage == "confirmation" and not any(arm in r["arms"] for r in rows)
                assert arm not in qualified[name]
                continue
            if stage == "confirmation":
                assert arm in qualified[name]
            prepared = [
                dict(r, candidate=(r["arms"] if lane == "robber" else r)[arm]) for r in rows
            ]
            stats = COMPARE(prepared, lane, "candidate")
            for cell in stats.values():
                n = cell["boards"]
                cell["flip_frequency_upper95_pp_if_zero"] = (
                    100 * (1 - 0.05 ** (1 / n)) if cell["gained"] + cell["lost"] == 0 else None
                )
            result["comparisons"][key + "/" + arm] = stats
            if stage in ("screen", "independent"):
                qualified.setdefault(name, [])
                full = stats["all"]
                if (
                    full["gained"] - full["lost"] >= 2
                    and full["changed_traces"] >= 4
                    and all(stats[f]["gained"] >= stats[f]["lost"] for f in ("mixed", "peers"))
                ):
                    qualified[name].append(arm)
    primary = ("roads/screen/roads", "monopoly/screen/payout", "robber/screen/belief")
    ordered = sorted(primary, key=lambda k: result["comparisons"][k]["all"]["paired_one_sided_p"])
    adjusted = 0
    result["holm_primary_one_sided"] = {}
    for i, name in enumerate(ordered):
        p = result["comparisons"][name]["all"]["paired_one_sided_p"]
        adjusted = max(adjusted, min(1, p * (len(ordered) - i)))
        result["holm_primary_one_sided"][name] = adjusted
    result["distinct_competitive_boards_played"] = len(stock)
    result["advanced_to_confirmation"] = qualified
    result["released_player"] = {}
    for field in ("peers", "mixed"):
        keys = [layout for layout, assignment in fields.items() if assignment[0] == field]
        result["released_player"][field] = {
            "wins": sum(stock[k]["winner"] == fields[k][1] for k in keys),
            "boards": len(keys),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("layouts", "run", "check"))
    args = parser.parse_args()
    if args.mode == "layouts":
        print(json.dumps(audit_layouts()[0], indent=2))
        return
    data = aggregate()
    out = HERE / "scoreboard.json"
    if args.mode == "run":
        out.write_text(json.dumps(data, indent=2) + "\n")
    else:
        assert data == json.loads(out.read_bytes())
    for name, groups in data["comparisons"].items():
        row = groups["all"]
        print(
            name,
            row["boards"],
            row["stock_wins"],
            row["challenger_wins"],
            row["gained"],
            row["lost"],
        )


if __name__ == "__main__":
    main()
