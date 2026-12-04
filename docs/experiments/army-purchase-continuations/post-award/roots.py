"""Find the first executable city versus settlement choice after the focal Army claim."""

import argparse
import gzip
import hashlib
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
BASE = runpy.run_path(str(STUDIES / "v8-conditional-settlement/forks/study.py"))
ARENA = BASE["arena"]
encode, sha, dump = (ARENA[k] for k in ("encode", "sha", "dump"))
DOMAIN, BOARDS = 998735, 96


def holder(v):
    seats = [p.player_id for p in v.players if p.has_largest_army]
    assert len(seats) <= 1
    return seats[0] if seats else None


def destinations(v, preferred):
    own = next(p for p in v.players if p.player_id == v.player_id)
    homes = [b.vertex for b in v.buildings if b.owner == own.player_id and b.level == 1]
    if not homes or not own.cities_left or not own.settlements_left:
        return None
    geometry = board_production(v.board)

    def pips(vertex):
        return int(geometry.pips[vertex].sum())

    connected = connected_settlement_sites(v.board, v.buildings, v.roads, own.player_id)
    choices = {x: None for x in connected}
    if own.roads_left:
        blocked = settlement_exclusion(v.board, v.buildings)
        for edge in sorted(connectable_road_edges(v.board, v.buildings, v.roads, own.player_id)):
            for vertex in v.board.edges[edge]:
                if vertex not in blocked:
                    choices.setdefault(vertex, edge)
    if not choices:
        return None
    site = min(choices, key=lambda x: (x != preferred, choices[x] is not None, -pips(x), x))
    return {"city": min(homes, key=lambda x: (-pips(x), x)), "site": site, "edge": choices[site]}


def ordinary(v):
    c = v.context
    return (
        c.kind == "PLAY_TURN"
        and c.turn_owner == v.player_id
        and c.has_rolled
        and not c.free_roads
        and c.offer is None
    )


def registration():
    env = ARENA["corrected_game"]()
    known = ARENA["previous_layouts"]()

    def layouts(d):
        if isinstance(d, dict):
            if isinstance(d.get("layout"), str):
                yield d["layout"]
            for x in d.values():
                yield from layouts(x)
        elif isinstance(d, list):
            for x in d:
                yield from layouts(x)

    for p in sorted(STUDIES.rglob("*.json")):
        if p.name in {
            "freeze.json",
            "schedule.json",
            "boards.json",
            "layouts.json",
        } and not p.is_relative_to(HERE):
            known.update(layouts(json.loads(p.read_bytes())))
    for offset in (998731, 998733):
        known.update(ARENA["layout"](env.reset(offset * 1000 + i).board) for i in range(128))
    schedule = []
    for i in range(BOARDS):
        b = DOMAIN * 1000 + i
        seat = i // 2 % 4
        schedule.append(
            {
                "board": b,
                "field": ARENA["FIELDS"][i % 2],
                "seat": seat,
                "layout": ARENA["layout"](env.reset(b).board),
                "chance": ARENA["_key"](b, DOMAIN, seat),
            }
        )
    unique = {r["layout"] for r in schedule}
    assert len(unique) == BOARDS and unique.isdisjoint(known)
    return {"schedule": schedule, "exclusions": len(known), "sources": sources()}


def sources():
    paths = [
        Path(__file__),
        HERE / "PROTOCOL.md",
        STUDIES / "v8-conditional-settlement/forks/study.py",
        STUDIES / "v8-expansion-choice/arena.py",
        STUDIES / "waiting-cost-pricer/arena/freeze.json",
    ]
    return {str(p.relative_to(STUDIES)): sha(p.read_bytes()) for p in paths}


def position(driver, actor, award, preferred):
    v = driver.view
    if v.player_id != driver.learner or not ordinary(v) or holder(v) != driver.learner:
        return None
    targets = destinations(v, preferred)
    if not targets:
        return None
    return {
        "award": award,
        "turn": v.context.turn_number,
        "targets": targets,
        "preferred": preferred,
        "own_points": v.own_victory_points,
        "public_points": [p.victory_points for p in v.players],
        "observation": observation_to_dict(v),
    }


def capture(slot):
    board, seat = slot["board"], slot["seat"]
    driver = ARENA["new_match"](board, seat, "heuristics")
    assert ARENA["layout"](driver.view.board) == slot["layout"]
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for i, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + i) % 4] = (
            PlannerPolicy() if role == "v8" else ARENA["Specialist"](role, slot["chance"])
        )
    actor = PlannerPolicy()
    tape = ARENA["ChanceTape"](slot["chance"], driver, reuse_observations=True)
    award = None
    reason = None
    trace = hashlib.sha256()
    for _ in range(5000):
        before = driver.view
        v = BASE["offer"](driver, actor)
        t = v.context.turn_number
        if v.context.version != before.context.version:
            trace.update(encode(["offer", before.context.version, asdict(v.context.offer)]))
        if award:
            if t > award["turn"] + 4:
                reason = "no_competing_plans"
            elif holder(v) != seat:
                reason = "lost_award_before_root"
            if reason:
                return {**slot, "award": award, "reason": reason, "prefix": trace.hexdigest()}, None
            root = position(driver, actor, award, actor.destination_plan.target)
            if root:
                return {**slot, **root, "prefix": trace.hexdigest()}, (driver, actor)
        action = actor.act(v) if v.player_id == seat else driver.opponent_action()
        assert any(action is a for a in v.legal_actions)
        trace.update(encode([v.context.version, v.player_id, asdict(action)]))
        step = tape.step(driver, v, action)
        if (
            not award
            and action.kind == "PLAY_KNIGHT_CARD"
            and v.player_id == seat
            and holder(v) != seat
            and holder(step.observation) == seat
        ):
            award = {
                "turn": t,
                "previous": holder(v),
                "scores_before": [p.victory_points for p in v.players],
                "version": v.context.version,
            }
        if step.terminated or step.truncated:
            result = BASE["terminal"](driver, step)
            return {
                **slot,
                "award": award,
                "reason": "ended_before_root" if award else "no_focal_award",
                "prefix": trace.hexdigest(),
                **result,
            }, None
    raise ValueError("Game did not finish")


def screen(slot):
    return capture(slot)[0]


def select(rows):
    pool = [r for r in rows if "observation" in r]

    def rank(r):
        return (r["award"]["previous"] is None, sha(f"{DOMAIN} {r['board']}".encode()))

    return sorted(r["board"] for r in sorted(pool, key=rank)[:12])


def data(path):
    return list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))


def save(path, rows):
    path.write_bytes(gzip.compress(b"".join(encode(row) + b"\n" for row in rows), mtime=0))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("lock", "run", "check"))
    cli.add_argument("--workers", type=int, default=2)
    args = cli.parse_args()
    lock = HERE / "schedule.json"
    if args.phase == "lock":
        assert not lock.exists()
        dump(lock, registration())
        return
    receipt = json.loads(lock.read_bytes())
    assert receipt["sources"] == sources()
    archive = HERE / "screen.jsonl.gz"
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(screen, receipt["schedule"]):
                rows.append(r)
                if len(rows) % 24 == 0:
                    print(len(rows), "screen boards", flush=True)
        save(archive, rows)
    rows = data(archive)
    assert [r["board"] for r in rows] == [s["board"] for s in receipt["schedule"]]
    chosen = {"screen_sha256": sha(gzip.decompress(archive.read_bytes())), "boards": select(rows)}
    out = HERE / "selection.json"
    if args.phase == "run":
        dump(out, chosen)
    else:
        assert json.loads(out.read_bytes()) == chosen
    print(len(rows), "screened", len(chosen["boards"]), "selected", flush=True)


if __name__ == "__main__":
    main()
