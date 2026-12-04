"""Enroll destination projects before acting, then label the first settlement at or beside each."""

import argparse
import gzip
import hashlib
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_roads import _contest, _routes
from colonist_rl.planner.opening_portfolios import _vertex_pips
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
PANEL = runpy.run_path(str(HERE.parents[1] / "v8-strategic-continuations/panel.py"))
ARENA = PANEL["ARENA"]
STAGES = {"development": (811370, 32), "holdout": (811371, 64)}
ECONOMIC = {
    "BUILD_ROAD",
    "BUILD_SETTLEMENT",
    "BUILD_CITY",
    "MARITIME_TRADE",
    "BUY_DEVELOPMENT_CARD",
}


def enroll(view, remembered, seen):
    if not (
        view.context.kind == "PLAY_TURN"
        and view.context.has_rolled
        and not view.context.free_roads
        and view.context.offer is None
        and 3 <= view.own_victory_points <= 8
        and any(a.kind in ECONOMIC for a in view.legal_actions)
    ):
        return []
    routes = _routes(view, 2)
    pips = _vertex_pips(view, suppress_robber=False)
    routes = {
        v: paths[0]
        for v, paths in routes.items()
        if sum(pips[v]) >= 3 and (view.players[view.player_id].settlements_left > 0)
    }
    if not routes:
        return []
    risk = _contest(view, routes)
    ports = {v for p in view.board.ports for v in p.vertices}
    quality = lambda v: sum(pips[v]) + 2 * (v in ports) - 2 * len(routes[v])
    # Select at most two naturally attractive sites before the focal player acts.
    primary = remembered if remembered in routes else max(routes, key=lambda v: (quality(v), -v))
    contested = [v for v in routes if v != primary and risk.get(v, (4, 0))[0] <= 1]
    candidates = [(primary, "remembered" if primary == remembered else "best")]
    if contested:
        candidates.append((max(contested, key=lambda v: (quality(v), -v)), "contested_alternative"))
    return [
        {
            "site": v,
            "enrollment": kind,
            "route": routes[v],
            "contest": risk.get(v, (4, 0)),
            "pips": sum(pips[v]),
        }
        for v, kind in candidates
        if v not in seen
    ]


def game(slot):
    projects, seen = [], set()
    last_turn = None

    class Observe(PlannerPolicy):
        def act(self, view):
            nonlocal last_turn
            if (
                view.player_id == slot["seat"]
                and view.context.turn_number != last_turn
                and len(seen) < 14
            ):
                memory = self.destination_plan.target if self.destination_plan else None
                items = enroll(view, memory, seen)
                if items:
                    last_turn = view.context.turn_number
                    payload = asdict(view)
                    board = payload.pop("board")
                    for item in items[: 14 - len(seen)]:
                        seen.add(item["site"])
                        projects.append((item, payload, board))
            return super().act(view)

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = PlannerPolicy
    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.dict(ARENA["run_game"].__globals__, {"PlannerPolicy": Observe}),
    ):
        raw, events = ARENA["run_game"](slot, "stock")
    native = {k: raw[k] for k in ("turn", "winner", "points", "trace", "deck")}
    labels = []
    for item, view, board in projects:
        site, root = item["site"], view["context"]
        neighbors = {n for edge in board["edges"] if site in edge for n in edge} - {site}
        future = [
            e
            for e in events
            if e[0] >= root["version"]
            and e[3] == "act"
            and e[4]["kind"] == "BUILD_SETTLEMENT"
            and e[4]["target"] in neighbors | {site}
        ]
        first = future[0] if future else None
        receipt = (
            None
            if first is None
            else {
                "seat": first[2],
                "site": first[4]["target"],
                "offset": first[1] - root["turn_number"],
                "version": first[0],
            }
        )
        labels.append(
            {
                **item,
                "view": view,
                "first": receipt,
                "terminal_offset": raw["turn"] - root["turn_number"],
            }
        )
    if slot["board"] % 1000 < 2:
        with patch.dict(sys.modules, {"candidate": shim}):
            ordinary, history = ARENA["run_game"](slot, "stock")
        assert history == events and ordinary["trace"] == raw["trace"]
    return {
        **slot,
        "native": native,
        "public_board": projects[0][2] if projects else None,
        "projects": labels,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=STAGES, default="development")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    lock = HERE / "assignments.json"
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    if args.mode == "lock":
        assert not lock.exists()
        manifests = {k: PANEL["schedule"](*spec) for k, spec in STAGES.items()}
        assert len({s["layout"] for rows in manifests.values() for s in rows}) == 96
        lock.write_text(
            json.dumps({"capture_sha256": digest(Path(__file__)), "schedules": manifests}, indent=2)
            + "\n"
        )
        return
    assignment = json.loads(lock.read_bytes())
    assert assignment["capture_sha256"] == digest(Path(__file__))
    slots = assignment["schedules"][args.stage]
    out = HERE / (args.stage + ".jsonl.gz")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            data = []
            for i, row in enumerate(pool.map(game, slots), 1):
                data.append(ARENA["encode"](row) + b"\n")
                if i % 8 == 0:
                    print(args.stage, i, "/", len(slots), flush=True)
        out.write_bytes(gzip.compress(b"".join(data), mtime=0))
    rows = [json.loads(s) for s in gzip.decompress(out.read_bytes()).splitlines()]
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        items = row["projects"]
        assert len(items) == len({p["site"] for p in items}) <= 14
        assert row["native"]["points"][row["native"]["winner"]] >= 10
        for project in items:
            v = project["view"]
            assert v["player_id"] == slot["seat"]
            assert project["terminal_offset"] == row["native"]["turn"] - v["context"]["turn_number"]
            assert (
                project["first"] is None
                or 0 <= project["first"]["offset"] <= project["terminal_offset"]
            )
    if args.mode == "replay":
        for row, slot in zip(rows[:2], slots[:2], strict=True):
            assert ARENA["encode"](game(slot)) == ARENA["encode"](row)
    print(args.stage, len(rows), sum(len(r["projects"]) for r in rows), flush=True)


if __name__ == "__main__":
    main()
