"""Replay both alternatives at two published road choices with the native historical gameplay."""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
HISTORICAL = Path("docs/experiments/v8-destination-race")
FEATURES = [
    Path("src/colonist_rl/planner/rival_purchase.py"),
    Path("src/colonist_rl/planner/rival_destination.py"),
]
KINDS = ("BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD", "BUILD_ROAD", "END_TURN")


def branch(row, arm, focal, rival, site, arena, base, public_views):
    from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
    from colonist_rl.planner.rival_destination import RivalDestinationPlanner
    from colonist_rl.planner.rival_purchase import forecast_rival_purchase

    root = row["root"]
    seat, version, start = row["seat"], root["version"], root["turn"]
    rolls = (rival - seat) % 4
    snapshots, rival_turn = {}, []
    decision = {}

    def save(key, view, rolls_left):
        assert view.player_id == seat
        source = observation_to_dict(view)
        restored = view_from_dict(source)
        assert restored == view
        public_views.append(
            {
                "board": row["board"],
                "arm": arm,
                "site": site,
                "checkpoint": key,
                "rival": rival,
                "rolls": rolls_left,
                "view": source,
            }
        )
        belief = next(b for b in view.beliefs if b.player_id == rival)
        q = forecast_rival_purchase(view, rival, rolls=rolls_left)
        assert q.support and abs(sum(q.probability(k) for k in KINDS) - 1) < 1e-8
        snapshots[key] = {
            "version": view.context.version,
            "turn": view.context.turn_number,
            "rolls_before_decision": rolls_left,
            "focal_hand": view.hand,
            "rival_public_lower": belief.lower,
            "rival_public_upper": belief.upper,
            "support": q.support,
            "kinds": {k: q.probability(k) for k in KINDS},
            "site": q.probability("BUILD_SETTLEMENT", site),
            "site_or_neighbor": q.closure_probability(view.board, site),
            "funded_sites": q.settlements,
            "expected_visible_points": q.expected_points,
        }

    class Capture(arena["ChanceTape"]):
        def step(self, driver, view, move):
            c = view.context
            at_road = c.version == version
            at_reply = (
                c.turn_number == start + rolls and c.turn_owner == rival and view.player_id == rival
            )
            if at_road:
                assert (
                    c.turn_number == start and view.player_id == seat and move.kind == "BUILD_ROAD"
                )
                expected = root["stock" if arm == "stock" else "selected"]
                assert move.target == expected
                save("before_road", view, rolls)
                if arm == "stock":
                    # Clone jointly to preserve object identity used by the native finish protections.
                    planner, obs, ordinary = deepcopy((focal, view, move))
                    controller = RivalDestinationPlanner()
                    choice = controller.choose(obs, ordinary, planner)
                    decision.update(
                        kind=choice.kind,
                        target=choice.target,
                        comparison=asdict(controller.last_decision)
                        if controller.last_decision
                        else None,
                        watched=controller.watched_sites,
                    )
            if at_reply:
                rival_turn.append(
                    [
                        move.kind,
                        move.target,
                        move.resource,
                        move.second_resource,
                        move.give,
                        move.receive,
                    ]
                )
            result = super().step(driver, view, move)
            if at_road:
                save("after_road", driver.env.observe(seat), rolls)
            if at_reply and move.kind in (
                "ROLL",
                "MARITIME_TRADE",
                "MOVE_ROBBER",
                "PLAY_YEAR_OF_PLENTY",
                "BUILD_ROAD",
            ):
                key = f"after_{move.kind.lower()}_{c.version}"
                save(key, driver.env.observe(seat), 0)
            return result

    slot = {k: row[k] for k in ("board", "chance", "seat", "field", "layout")}
    with patch.dict(arena, {"ChanceTape": Capture}):
        raw, _, purchases = base["game"](slot, focal)
    result = base["result"](raw)
    assert result == row[arm] and "after_road" in snapshots and rival_turn
    board = arena["corrected_game"]().reset(row["board"]).board
    area = {site} | {v for edge in board.edges if site in edge for v in edge}
    first = next(
        (
            p
            for p in purchases
            if p["version"] > version and p["move"] == "BUILD_SETTLEMENT" and p["target"] in area
        ),
        None,
    )
    assert first
    observed = next(m for m in rival_turn if m[0] in KINDS)
    return {
        "edge": root["stock" if arm == "stock" else "selected"],
        "forecasts": snapshots,
        "new_controller_on_stock_prefix": decision or None,
        "native_rival_turn": rival_turn,
        "observed_first_purchase_or_pass": observed[:2],
        "first_settlement_at_or_adjacent": {k: first[k] for k in ("turn", "actor", "target")},
        "ending": result,
    }


def reconstruct(output):
    prior = ROOT / HISTORICAL
    sys.path.insert(0, str(prior / "road-pairs"))
    import site20
    from anchor_futures import Forced, original

    with gzip.open(prior / "road-pairs/screen-games.jsonl.gz") as f:
        twenty = next(r for r in map(json.loads, f) if r["board"] == 811390015)
    cases = {}
    public_views = []
    for site, rival, row in ((20, 2, twenty), (31, 3, original())):
        trial = {}
        for arm in ("stock", "roads"):
            if site == 20:
                focal = site20.PairRoad(shadow=arm == "stock")
            else:
                focal = Forced("stock" if arm == "stock" else "site_edge", row["root"]["version"])
            trial[arm] = branch(
                row, arm, focal, rival, site, site20.ARENA, site20.BASE, public_views
            )
        assert (
            trial["stock"]["forecasts"]["before_road"] == trial["roads"]["forecasts"]["before_road"]
        )
        cases[site] = {
            "board": row["board"],
            "focal": row["seat"],
            "rival": rival,
            "root_turn": row["root"]["turn"],
            "root_version": row["root"]["version"],
            "field": row["field"],
            "branches": trial,
        }
    encoded = b"".join(
        json.dumps(r, sort_keys=True, separators=(",", ":")).encode() + b"\n" for r in public_views
    )
    output.with_name("public-views.jsonl.gz").write_bytes(gzip.compress(encoded, mtime=0))
    payload = {
        "public_views": {
            "records": len(public_views),
            "uncompressed_sha256": hashlib.sha256(encoded).hexdigest(),
        },
        "native_revision": "63b5c19e",
        "archive_revision": "89209e3d",
        "production_modules": {
            p.name: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in FEATURES
        },
        "cases": cases,
    }
    output.write_text(json.dumps(payload, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check", "inside"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.mode == "inside":
        reconstruct(args.output)
        return
    with tempfile.TemporaryDirectory(prefix="colonist-rival-purchase-roads-") as scratch:
        repo = Path(scratch) / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--no-checkout", str(ROOT), str(repo)],
            check=True,
        )
        subprocess.run(["git", "checkout", "--quiet", "--detach", "63b5c19e"], cwd=repo, check=True)
        subprocess.run(
            ["git", "restore", "--source=89209e3d", "--worktree", "--", str(HISTORICAL)],
            cwd=repo,
            check=True,
        )
        for path in (*FEATURES, Path(__file__).resolve().relative_to(ROOT)):
            dest = repo / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / path, dest)
        output = Path(scratch) / "results.json"
        executable = repo / Path(__file__).resolve().relative_to(ROOT)
        subprocess.run(
            [sys.executable, str(executable), "inside", "--output", str(output)],
            cwd=repo,
            check=True,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join(map(str, (repo / "src", repo))),
                "PYTHONDONTWRITEBYTECODE": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "OMP_NUM_THREADS": "1",
                "VECLIB_MAXIMUM_THREADS": "1",
            },
        )
        for generated in (output, output.with_name("public-views.jsonl.gz")):
            dest = HERE / generated.name
            if args.mode == "run":
                shutil.copyfile(generated, dest)
            identical = (
                gzip.decompress(dest.read_bytes()) == gzip.decompress(generated.read_bytes())
                if dest.suffix == ".gz"
                else dest.read_bytes() == generated.read_bytes()
            )
            assert identical, dest.name
        print("Verified native histories and public forecasts for sites 20 and 31.")


if __name__ == "__main__":
    main()
