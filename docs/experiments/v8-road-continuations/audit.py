"""Verify frozen schedules and calculate focal wins directly from native game journals."""

import argparse
import gzip
import hashlib
import json
import re
import runpy
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRIOR = "0670d428"
COMPARE = runpy.run_path(str(HERE.parent / "v8-routes-to-ten/audit.py"))["compare"]
LAYOUT = re.compile(rb'"layout"\s*:\s*"([0-9a-f]{64})"')
# lane, lock, journal prefix, challenger, screen domain/boards, reserve domain/boards
PANELS = {
    "award": ("award", "freeze.json", "", "roads", 811350, 48, 811351, 64),
    "purchases": ("purchases", "freeze.json", "", "candidate", 811352, 48, 811353, 64),
    "ledger": ("award", "ledger-freeze.json", "ledger-", "roads", 811357, 32, 811358, 64),
    "claim": ("claim", "freeze.json", "", "claim", 811355, 32, 811356, 64),
    "search": ("search", "freeze.json", "", "roads", 811361, 32, 811362, 64),
}


def previous_layouts():
    listing = subprocess.check_output(
        ["git", "ls-tree", "-rz", PRIOR, "docs/experiments"], cwd=ROOT
    )
    objects = {}
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        details, filename = entry.split(b"\t", 1)
        if filename.endswith((b".json", b".jsonl", b".jsonl.gz", b".json.gz")):
            objects[details.split()[2]] = filename.endswith(b".gz")
    layouts = set()
    # Stream each distinct historical blob once, including compressed decision logs.
    with tempfile.TemporaryFile() as requests:
        requests.write(b"\n".join(objects) + b"\n")
        requests.seek(0)
        with subprocess.Popen(
            ["git", "cat-file", "--batch"], cwd=ROOT, stdin=requests, stdout=subprocess.PIPE
        ) as batch:
            for oid, compressed in objects.items():
                key, kind, size = batch.stdout.readline().split()
                assert key == oid and kind == b"blob"
                raw = batch.stdout.read(int(size))
                assert batch.stdout.read(1) == b"\n"
                layouts.update(
                    m.decode() for m in LAYOUT.findall(gzip.decompress(raw) if compressed else raw)
                )
            assert batch.wait() == 0
    return layouts


def schedules():
    history = previous_layouts()
    seen = set()
    chances = set()
    out = {}
    for name, (folder, manifest, _, _, domain, n, domain2, n2) in PANELS.items():
        groups = json.loads((HERE / folder / manifest).read_bytes())["schedule"]
        for stage, start, count in (("screen", domain, n), ("confirmation", domain2, n2)):
            rows = groups[stage]
            assert len(rows) == count
            assert [r["board"] for r in rows] == list(range(start * 1000, start * 1000 + count))
            assert Counter((r["field"], r["seat"]) for r in rows) == {
                (f, s): count // 8 for f in ("peers", "mixed") for s in range(4)
            }
            for r in rows:
                layout = r["layout"]
                assert (
                    len(layout) == 64
                    and layout not in history
                    and layout not in seen
                    and r["chance"] not in chances
                )
                seen.add(layout)
                chances.add(r["chance"])
            out[name + "/" + stage] = rows
    return {
        "verified_prior_revision": PRIOR,
        "prior_layouts": len(history),
        "new_including_reserves": len(seen),
        "new_layouts_sha256": hashlib.sha256("".join(sorted(seen)).encode()).hexdigest(),
    }, out


def gates(groups):
    full = groups["all"]
    return (
        full["changed_traces"] >= 4
        and full["gained"] - full["lost"] >= 2
        and all(groups[f]["gained"] >= groups[f]["lost"] for f in ("peers", "mixed"))
    )


def check_purchase_registration():
    directory = HERE / "purchases"
    receipt = json.loads((directory / "runner-repair.json").read_bytes())
    before = (directory / "freeze-initial.json").read_bytes()
    after = (directory / "freeze.json").read_bytes()
    assert hashlib.sha256(before).hexdigest() == receipt["before_sha256"]
    assert hashlib.sha256(after).hexdigest() == receipt["after_sha256"]
    original, corrected = json.loads(before), json.loads(after)
    hashes = original["source"]["candidate_files"]
    assert hashes["experiment.py"] == receipt["original_driver_sha256"]
    hashes["experiment.py"] = receipt["corrected_driver_sha256"]
    assert original == corrected
    runner = (directory / "experiment.py").read_text()
    new_line, old_line = (receipt["changed_line"][k] for k in ("after", "before"))
    assert runner.count(new_line) == 1
    prior_runner = runner.replace(new_line, old_line)
    assert hashlib.sha256(prior_runner.encode()).hexdigest() == receipt["original_driver_sha256"]


def group_results():
    check_purchase_registration()
    layout, slots = schedules()
    comparisons = {}
    journals = {}
    advance = {}
    play = 0
    for name, (folder, _, prefix, arm, *_) in PANELS.items():
        for stage in ("screen", "confirmation"):
            file = HERE / folder / f"{prefix}{stage}-games.jsonl.gz"
            key = name + "/" + stage
            if stage == "confirmation" and not advance[name]:
                assert not file.exists()
                continue
            raw = gzip.decompress(file.read_bytes())
            rows = list(map(json.loads, raw.splitlines()))
            for r, s in zip(rows, slots[key], strict=True):
                assert all(r[k] == v for k, v in s.items())
                assert all(len(r[a]["trace"]) == 64 for a in ("stock", arm))
            stats = COMPARE(rows, name, arm)
            play += len(rows)
            for gr in stats.values():
                gr["zero_flip_upper95_pp"] = (
                    100 * (1 - 0.05 ** (1 / gr["boards"]))
                    if gr["gained"] == gr["lost"] == 0
                    else None
                )
            if stage == "screen":
                advance[name] = gates(stats)
            comparisons[key] = stats
            journals[key] = hashlib.sha256(raw).hexdigest()
    ps = sorted((comparisons[k + "/screen"]["all"]["paired_one_sided_p"], k) for k in PANELS)
    adjusted = {}
    previous = 0
    for i, (p, k) in enumerate(ps):
        previous = max(previous, min(1.0, p * (len(ps) - i)))
        adjusted[k] = previous
    return {
        "layouts": layout,
        "distinct_paired_boards_played": play,
        "opened_confirmation": advance,
        "comparisons": comparisons,
        "one_sided_holm_across_implemented_screens": adjusted,
        "journal_sha256": journals,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "layouts"))
    args = p.parse_args()
    if args.mode == "layouts":
        print(schedules()[0])
        return
    result = group_results()
    path = HERE / "scoreboard.json"
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    for name, groups in result["comparisons"].items():
        print(
            name,
            {
                k: groups["all"][k]
                for k in (
                    "boards",
                    "stock_wins",
                    "challenger_wins",
                    "changed_traces",
                    "gained",
                    "lost",
                )
            },
        )


if __name__ == "__main__":
    main()
