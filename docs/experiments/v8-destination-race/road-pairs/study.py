"""Play independent two-destination road assignments to ten and audit the six earlier switches."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from player_pair import HERE, PairRoad

from tools.fast_paired_study import _configure_worker, _single_thread_environment

ROADS = runpy.run_path(str(HERE.parent / "roads/study.py"))
BASE = ROADS["BASE"]


def pin():
    return {
        "underlying": ROADS["identity"](),
        "sources": {
            name: BASE["sha"]((HERE / name).read_bytes())
            for name in ("player_pair.py", "study.py", "PROTOCOL.md")
        },
    }


def play(task):
    slot, v = task

    def build(**kwargs):
        return PairRoad(**kwargs, only_version=v)

    with patch.dict(ROADS["play"].__globals__, {"RaceRoad": build}):
        return ROADS["play"](slot)


def describe(rows):
    out = ROADS["summary"](rows)
    changed = [r for r in rows if r["root"]]
    menus = [m for r in rows for m in r["menus"]]
    out["priced_menus"] = sum(bool(m["pairs"]) for m in menus)
    out["priced_boards"] = sum(any(m["pairs"] for m in r["menus"]) for r in rows)
    out["contested_menus"] = sum(any(c["risk"] >= 0.08 for c in m["pairs"]) for m in menus)
    out["contested_boards"] = sum(
        any(c["risk"] >= 0.08 for m in r["menus"] for c in m["pairs"]) for r in rows
    )
    for field in ("stock", "roads"):
        out[field + "_outcomes"] = {}
        for site in ("stock_target", "selected_target"):
            out[field + "_outcomes"][site] = dict(
                Counter(r[field + "_outcome"][site]["label"] for r in changed)
            )
        out[field + "_outcomes"]["gained_both"] = sum(
            all(
                r[field + "_outcome"][s]["label"] == "own_exact"
                for s in ("stock_target", "selected_target")
            )
            for r in changed
        )
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("screen", "confirmation", "archive"), default="screen")
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    f = HERE / "freeze.json"
    if a.mode == "lock":
        assert not f.exists()
        schedules = {
            s: BASE["PANEL"]["schedule"](d, 64)
            for s, d in (("screen", 811390), ("confirmation", 811391))
        }
        assert len({r["layout"] for rows in schedules.values() for r in rows}) == 128
        BASE["dump"](f, {"source": pin(), "schedule": schedules})
        return
    manifest = json.loads(f.read_bytes())
    assert manifest["source"] == pin()
    old = None
    if a.stage == "archive":
        old = [
            r for r in BASE["read_rows"](HERE.parent / "roads/screen-games.jsonl.gz") if r["root"]
        ]
        assert len(old) == 6
        tasks = [({k: r[k] for k in ROADS["SLOT"]}, r["root"]["version"]) for r in old]
    else:
        if a.stage == "confirmation":
            assert describe(BASE["read_rows"](HERE / "screen-games.jsonl.gz"))["gate"]
        tasks = [(s, None) for s in manifest["schedule"][a.stage]]
    journal = HERE / (a.stage + "-games.jsonl.gz")
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(play, tasks):
                rows.append(r)
                if len(rows) % 8 == 0 or a.stage == "archive":
                    print("Played", len(rows), "/", len(tasks), flush=True)
        BASE["write_rows"](journal, rows)
    rows = BASE["read_rows"](journal)
    for i, (r, (s, v)) in enumerate(zip(rows, tasks, strict=True)):
        assert all(r[k] == val for k, val in s.items())
        assert bool(r["root"]) == (r["stock"]["trace"] != r["roads"]["trace"])
        if old is not None:
            assert (
                r["stock"] == old[i]["stock"]
                and len(r["menus"]) == 1
                and r["menus"][0]["version"] == v
            )
            if (
                r["root"]
                and r["root"]["selected"] == old[i]["root"]["selected"]
                and r["root"]["target"] == old[i]["root"]["target"]
            ):
                assert r["roads"] == old[i]["roads"]
    if old is None:
        result = describe(rows)
    else:
        result = {
            "per_board": [
                {
                    "board": r["board"],
                    "stock_won": r["stock"]["winner"] == r["seat"],
                    "new_won": r["roads"]["winner"] == r["seat"],
                    "old_won": o["roads"]["winner"] == r["seat"],
                    "stock_edge": o["root"]["stock"],
                    "old_edge": o["root"]["selected"],
                    "new_edge": r["menus"][0]["selected"],
                }
                for r, o in zip(rows, old, strict=True)
            ]
        }
    result.update(
        manifest_sha256=BASE["sha"](f.read_bytes()),
        journal_sha256=BASE["sha"](gzip.decompress(journal.read_bytes())),
    )
    dest = HERE / (a.stage + "-summary.json")
    if a.mode == "run":
        BASE["dump"](dest, result)
    else:
        assert result == json.loads(dest.read_bytes())
    if a.mode == "replay":
        chosen = []
        for field in ("peers", "mixed"):
            ix = [i for i, r in enumerate(rows) if r["field"] == field]
            chosen.append(next((i for i in ix if rows[i]["root"]), ix[0]))
        for i in chosen:
            assert BASE["encode"](rows[i]) == BASE["encode"](play(tasks[i]))
    print(result["groups"]["all"] if old is None else result["per_board"])


if __name__ == "__main__":
    main()
