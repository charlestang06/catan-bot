"""Independent full-game check of the unchanged Year of Plenty finisher."""

import argparse
import gzip
import json
import runpy
import subprocess
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

from study import ARENA, HERE, collect

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def pair(slot):
    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    with patch.dict("sys.modules", {"candidate": stub}):
        stock, _ = ARENA["run_game"](slot, "stock")
    return collect({**slot, "stock": stock})


def summary(rows):
    output = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        output[field] = {
            "boards": len(group),
            "eligible_boards": sum(r["menus"] > 0 for r in group),
            "eligible_menus": sum(r["menus"] for r in group),
            "protected_menus": sum(r["guarded"] for r in group),
            "proofs": sum(r["root"] is not None for r in group),
            "changed_traces": sum(r["trace"] != r["stock_trace"] for r in group),
            "earlier_wins": sum(
                r["winner"] == r["stock_winner"] == r["seat"] and r["turn"] < r["stock_turn"]
                for r in group
            ),
            "wins": sum(r["winner"] == r["seat"] for r in group),
            "stock_wins": sum(r["stock_winner"] == r["seat"] for r in group),
            "gained": sum(r["winner"] == r["seat"] != r["stock_winner"] for r in group),
            "lost": sum(r["stock_winner"] == r["seat"] != r["winner"] for r in group),
        }
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["lock", "run", "check"])
    p.add_argument("--workers", default=2, type=int)
    args = p.parse_args()
    manifest = HERE / "fresh-freeze.json"
    if args.mode == "lock":
        assert not manifest.exists()
        panel = runpy.run_path(str(HERE.parent / "panel.py"))
        slots = panel["schedule"](811240, 64)
        check = runpy.run_path(str(HERE.parent / "layouts.py"))
        old = set()
        for prior in check["audit"]()["sources"]:
            raw = subprocess.check_output(
                ["git", "show", check["BASE"] + ":" + prior], cwd=check["ROOT"]
            )
            old.update(check["hashes"](json.loads(raw)))
        for lane in ("endgame", "midgame", "discard"):
            old.update(
                check["hashes"](json.loads((HERE.parent / lane / "freeze.json").read_bytes()))
            )
        assert not {s["layout"] for s in slots} & old
        ARENA["dump"](
            manifest,
            {
                "baseline": "524225b9",
                "schedule": slots,
                "sources": {
                    p.name: ARENA["sha"](p.read_bytes())
                    for p in (HERE / "study.py", HERE / "PROTOCOL.md")
                },
            },
        )
        return
    frozen = json.loads(manifest.read_bytes())
    for name, digest in frozen["sources"].items():
        assert ARENA["sha"]((HERE / name).read_bytes()) == digest
    slots = frozen["schedule"]
    journal = HERE / "fresh-boards.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, row in enumerate(pool.map(pair, slots), 1):
                rows.append(row)
                if i % 16 == 0:
                    print("Verified", i, "fresh paired boards", flush=True)
        journal.write_bytes(
            gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0)
        )
    raw = gzip.decompress(journal.read_bytes())
    rows = [json.loads(line) for line in raw.splitlines()]
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[key] == slot[key] for key in ("layout", "board", "seat", "field", "chance"))
        if row["root"] is None:
            assert row["stock_trace"] == row["trace"]
            assert (row["winner"], row["turn"]) == (row["stock_winner"], row["stock_turn"])
        else:
            assert row["winner"] == row["seat"] and row["turn"] == row["root"]["turn"]
    outcome = {"journal_sha256": ARENA["sha"](raw), "groups": summary(rows)}
    output = HERE / "fresh-results.json"
    if args.mode == "run":
        ARENA["dump"](output, outcome)
    else:
        assert json.loads(output.read_bytes()) == outcome
    print(json.dumps(outcome["groups"]))


if __name__ == "__main__":
    main()
