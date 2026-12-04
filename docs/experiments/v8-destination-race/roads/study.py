"""Run the public-race road policy on seat-balanced fresh boards and the prior blocked site."""

import argparse
import gzip
import json
import runpy
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from player import HERE, RaceRoad, after_road, predict

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.race_to_ten import _PublicRace
from tools.fast_paired_study import _configure_worker, _single_thread_environment

EXP = HERE.parents[1]
sys.path.insert(0, str(EXP / "v8-tactical-decisions/roads"))
BASE = runpy.run_path(str(EXP / "v8-tactical-decisions/roads/study.py"))
COMPARE = runpy.run_path(str(EXP / "v8-routes-to-ten/audit.py"))["compare"]
ARENA, SLOT = BASE["ARENA"], BASE["SLOT"]


def identity():
    source_root = EXP.parents[1]
    tracked = subprocess.check_output(
        [
            "git",
            "diff",
            "--name-only",
            "63b5c19e",
            "--",
            "src/colonist_rl",
            "tools/fast_paired_study.py",
        ],
        cwd=source_root,
        text=True,
    )
    assert not tracked
    files = [
        HERE / "player.py",
        HERE / "study.py",
        HERE / "PROTOCOL.md",
        HERE.parent / "forecast/race.py",
        EXP / "v8-expansion-choice/arena.py",
        EXP / "v8-tactical-decisions/roads/award_road.py",
        EXP / "v8-tactical-decisions/roads/study.py",
        EXP / "v8-road-continuations/search/screen-games.jsonl.gz",
    ]
    return {
        "revision": "63b5c19e",
        "release_tree": subprocess.check_output(
            ["git", "rev-parse", "63b5c19e^{tree}"], cwd=source_root, text=True
        ).strip(),
        "source_sha256": {
            str(f.relative_to(source_root)): BASE["sha"](f.read_bytes()) for f in files
        },
    }


def first_arrival(slot, records, root, site, board, finish):
    if site is None:
        return None
    closing = {site, *(v for e in board.edges if site in e for v in e)}
    event = next(
        (
            e
            for e in records
            if e["version"] > root["version"]
            and e["move"] == "BUILD_SETTLEMENT"
            and e["target"] in closing
        ),
        None,
    )
    if event:
        by = "own" if event["actor"] == slot["seat"] else "rival"
        where = "exact" if event["target"] == site else "adjacent"
        elapsed = event["turn"] - root["turn"]
        label = by + "_" + where
        return {
            "site": site,
            "label": label,
            "actor": event["actor"],
            "vertex": event["target"],
            "turn": event["turn"],
            "elapsed_table_turns": elapsed,
            "by_eight": label if elapsed < 8 else "open",
        }
    return {
        "site": site,
        "label": "open",
        "by_eight": "open",
        "actor": None,
        "vertex": None,
        "turn": None,
        "elapsed_table_turns": None,
        "terminal_turn": finish,
    }


def outcomes(slot, run, root, board):
    raw, _, records = run
    edge = next(e for e in records if e["version"] == root["version"])
    assert edge["actor"] == slot["seat"] and edge["move"] == "BUILD_ROAD"
    assert edge["focal_points"] == root["points_now"] and edge["holder"] == root["holder"]
    return {
        "after_road": edge,
        "stock_target": first_arrival(slot, records, root, root["stock_site"], board, raw["turn"]),
        "selected_target": first_arrival(slot, records, root, root["target"], board, raw["turn"]),
        "later_focal_sites": [
            [e["turn"], e["target"]]
            for e in records
            if e["version"] > root["version"]
            and e["move"] == "BUILD_SETTLEMENT"
            and e["actor"] == slot["seat"]
        ],
    }


def play(slot):
    pos = lambda raw: BASE["result"](raw[0])
    shadow = RaceRoad(shadow=True)
    left = BASE["game"](slot, shadow)
    if slot["board"] % 1000 < 2:
        native = BASE["game"](slot, PlannerPolicy(), native_stock=True)
        assert left[0]["trace"] == native[0]["trace"] and left[1] == native[1]
    changed = [r for r in shadow.menus if r["status"] == "switch"]
    assert len(changed) <= 1
    root = next(iter(changed), None)
    right = left
    row = {
        **slot,
        "deck": left[0]["deck"],
        "menus": shadow.menus,
        "census": dict(shadow.stats),
        "root": root,
    }
    if root:
        actor = RaceRoad()
        right = BASE["game"](slot, actor)
        assert actor.decisions == [root]
        BASE["verify_pair"](slot, root, root["selected"], left, right)
        board = ARENA["corrected_game"]().reset(slot["board"]).board
        row["stock_outcome"], row["roads_outcome"] = (
            outcomes(slot, run, root, board) for run in (left, right)
        )
    row["stock"], row["roads"] = pos(left), pos(right)
    return row


def summary(rows):
    groups = COMPARE(rows, "roads", "roads")
    counts = sum((Counter(r["census"]) for r in rows), Counter())
    roots = [r for r in rows if r["root"]]
    return {
        "groups": groups,
        "gate": (
            groups["all"]["changed_traces"] >= 4
            and groups["all"]["gained"] - groups["all"]["lost"] >= 2
            and all(groups[f]["delta_pp"] >= 0 for f in ("mixed", "peers"))
        ),
        "census": dict(counts),
        "compared_boards": sum(bool(r["menus"]) for r in rows),
        "changed_boards": [r["board"] for r in roots],
        "selected_target_at_eight": {
            arm: dict(Counter(r[arm + "_outcome"]["selected_target"]["by_eight"] for r in roots))
            for arm in ("stock", "roads")
        },
        "selected_target_by_finish": {
            arm: dict(Counter(r[arm + "_outcome"]["selected_target"]["label"] for r in roots))
            for arm in ("stock", "roads")
        },
    }


def known():
    old = next(
        r
        for r in BASE["read_rows"](EXP / "v8-road-continuations/search/screen-games.jsonl.gz")
        if r["board"] == 811361011
    )
    slot = {k: old[k] for k in SLOT}
    native_version = old["root"]["version"]
    board = ARENA["corrected_game"]().reset(slot["board"]).board

    class Known(RaceRoad):
        def __init__(self, forced):
            super().__init__(shadow=True, only_version=native_version)
            self.forced = forced
            self.pre = None
            self.projected = None

        def act(self, view):
            stock = super().act(view)
            if view.context.version != native_version:
                return stock
            assert stock.target == 7 and stock.kind == "BUILD_ROAD"
            selected = next(
                a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == self.forced
            )
            state = after_road(view, _PublicRace(view)._project_root(selected))
            self.pre = predict(view, 31)
            self.projected = predict(state, 31)
            return selected

    output = {}
    for name, edge in (("stock", 7), ("previous_direction", 39)):
        policy = Known(edge)
        real = []

        class Capture(ARENA["ChanceTape"]):
            def step(self, driver, view, action, *, expected=edge, bucket=real):
                result = super().step(driver, view, action)
                if view.context.version == native_version:
                    assert (
                        result.observation.player_id == slot["seat"] and action.target == expected
                    )
                    bucket.append(predict(result.observation, 31))
                return result

        with patch.dict(ARENA, {"ChanceTape": Capture}):
            raw, _, buildings = BASE["game"](slot, policy)
        assert BASE["result"](raw) == old["stock" if name == "stock" else "roads"]
        assert len(real) == 1
        menu = next(r for r in policy.menus if r["version"] == native_version)
        label = first_arrival(slot, buildings, old["root"], 31, board, raw["turn"])
        output[name] = {
            "edge": edge,
            "before": policy.pre,
            "after_projected": policy.projected,
            "after_native": real[0],
            "race": label,
            "finish": BASE["result"](raw),
            "difference_native_projected": max(
                abs(real[0][k] - policy.projected[k])
                for k in ("own_exact", "own_adjacent", "rival_first", "open")
            ),
        }
    return {
        **slot,
        "version": native_version,
        "turn": old["root"]["turn"],
        "race_road_decision": menu,
        "branches": output,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("screen", "confirmation", "archive"), default="screen")
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    frozen = HERE / "freeze.json"
    if a.mode == "lock":
        assert not frozen.exists()
        schedules = {
            s: BASE["PANEL"]["schedule"](d, 64)
            for s, d in (("screen", 811372), ("confirmation", 811373))
        }
        assert len({r["layout"] for rows in schedules.values() for r in rows}) == 128
        BASE["dump"](frozen, {"source": identity(), "schedule": schedules})
        return
    manifest = json.loads(frozen.read_bytes())
    assert identity() == manifest["source"]
    if a.stage == "archive":
        file = HERE / "archive.json"
        if a.mode in ("run", "replay"):
            result = known()
            if a.mode == "run":
                BASE["dump"](file, result)
            else:
                assert BASE["encode"](result) == BASE["encode"](json.loads(file.read_bytes()))
        result = json.loads(file.read_bytes())
        assert result["branches"]["previous_direction"]["race"]["vertex"] == 32
        assert result["branches"]["previous_direction"]["race"]["elapsed_table_turns"] == 2
        print(
            result["race_road_decision"]["status"],
            {k: r["race"] for k, r in result["branches"].items()},
        )
        return
    if a.stage == "confirmation":
        assert summary(BASE["read_rows"](HERE / "screen-games.jsonl.gz"))["gate"]
    schedule = manifest["schedule"][a.stage]
    journal = HERE / f"{a.stage}-games.jsonl.gz"
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(play, schedule):
                rows.append(row)
                if len(rows) % 8 == 0:
                    print("Played", len(rows), "/", len(schedule), flush=True)
        BASE["write_rows"](journal, rows)
    rows = BASE["read_rows"](journal)
    for r, s in zip(rows, schedule, strict=True):
        assert all(v == r[k] for k, v in s.items())
        assert bool(r["root"]) == (r["stock"]["trace"] != r["roads"]["trace"])
    report = summary(rows)
    report.update(
        source_sha256=BASE["sha"](frozen.read_bytes()),
        journal_sha256=BASE["sha"](gzip.decompress(journal.read_bytes())),
    )
    file = HERE / f"{a.stage}-summary.json"
    if a.mode == "run":
        BASE["dump"](file, report)
    else:
        assert report == json.loads(file.read_bytes())
    if a.mode == "replay":
        for field in ("peers", "mixed"):
            candidates = [r for r in rows if r["field"] == field]
            row = next(
                (r for r in candidates if r["root"]),
                next((r for r in candidates if r["menus"]), candidates[0]),
            )
            assert BASE["encode"](row) == BASE["encode"](play({k: row[k] for k in SLOT}))
    print(report["groups"]["all"], report["census"], flush=True)


if __name__ == "__main__":
    main()
