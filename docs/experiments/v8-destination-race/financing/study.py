"""Trace purchases and resource-changing actions on the turns of held-out rival closures."""

import argparse
import gzip
import json
import runpy
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ARENA = runpy.run_path(str(HERE.parents[1] / "v8-expansion-choice/arena.py"))
SOURCE = HERE.parent / "forecast/holdout.jsonl.gz"


def rows():
    selected = []
    for r in map(json.loads, gzip.decompress(SOURCE.read_bytes()).splitlines()):
        group = defaultdict(list)
        for pr in r["projects"]:
            event = pr["first"]
            if event and event["offset"] < 8 and event["seat"] != r["seat"]:
                group[event["version"]].append(pr)
        if group:
            selected.append((r, group))
    return selected


def play(task):
    row, events = task
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = PlannerPolicy
    with patch.dict(sys.modules, {"candidate": shim}):
        game, actions = ARENA["run_game"](row, "stock")
    assert game["trace"] == row["native"]["trace"] and game["winner"] == row["native"]["winner"]
    found = []
    for version, projects in events.items():
        claim = next(e for e in actions if e[0] == version and e[3] == "act")
        t, q = claim[1], claim[2]
        assert all(
            (pr["first"]["seat"], pr["first"]["site"]) == (q, claim[4]["target"]) for pr in projects
        )
        assert claim[4]["kind"] == "BUILD_SETTLEMENT"
        turn = [e for e in actions if e[1] == t and e[0] <= version]
        transfers = []
        offers = {e[4]["offer_id"]: e[4] for e in actions if e[3] == "offer" and e[0] < version}
        for e in turn:
            if e[3] == "act" and e[4]["kind"] == "ACCEPT_TRADE":
                o = offers[e[4]["offer_id"]]
                if q in (o["recipient"], o["proposer"]):
                    transfers.append(o)
        moves = [e[4]["kind"] for e in turn if e[3] == "act" and e[2] == q and e[0] < version]
        funding = {
            "maritime": "MARITIME_TRADE" in moves,
            "completed_domestic": bool(transfers),
            "robber_move": "MOVE_ROBBER" in moves,
            "year_of_plenty": "PLAY_YEAR_OF_PLENTY" in moves,
            "monopoly": "PLAY_MONOPOLY" in moves,
            "road_building_card": "PLAY_ROAD_BUILDING" in moves,
            "knight": "PLAY_KNIGHT" in moves,
            "built_road": "BUILD_ROAD" in moves,
        }
        found.append(
            {
                "board": row["board"],
                "trace": game["trace"],
                "actor": q,
                "turn": t,
                "version": version,
                "settled": claim[4]["target"],
                "projects": [
                    {
                        "site": pr["site"],
                        "first": pr["first"],
                        "turn": pr["view"]["context"]["turn_number"],
                    }
                    for pr in projects
                ],
                "before_claim": moves,
                "trades": transfers,
                "funding": funding,
            }
        )
    return found


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    out = HERE / "receipts.json"
    tasks = rows()
    if args.mode in ("run", "replay"):
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as ex,
        ):
            obs = [o for data in ex.map(play, tasks) for o in data]
        if args.mode == "run":
            ARENA["dump"](out, obs)
        else:
            assert ARENA["encode"](obs) == ARENA["encode"](json.loads(out.read_bytes()))
    data = json.loads(out.read_bytes())
    expected = {(r["board"], v) for r, group in tasks for v in group}
    assert len(data) == len(expected) and expected == {(e["board"], e["version"]) for e in data}
    result = {
        "boards": len(tasks),
        "rival_claims": len(data),
        "project_labels": sum(len(e["projects"]) for e in data),
        "claims_with": dict(
            sum((Counter(k for k, v in e["funding"].items() if v) for e in data), Counter())
        ),
        "with_trade_or_played_dev": sum(
            any(
                e["funding"][k]
                for k in (
                    "maritime",
                    "completed_domestic",
                    "year_of_plenty",
                    "monopoly",
                    "road_building_card",
                    "knight",
                )
            )
            for e in data
        ),
        "capture_sha256": ARENA["sha"](SOURCE.read_bytes()),
        "receipt_sha256": ARENA["sha"](out.read_bytes()),
    }
    dest = HERE / "summary.json"
    if args.mode == "run":
        ARENA["dump"](dest, result)
    else:
        assert result == json.loads(dest.read_bytes())
    print(result)


if __name__ == "__main__":
    main()
