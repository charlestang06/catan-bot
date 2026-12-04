"""Can the focal hand pay for settlement 31 before choosing award road 39?"""

import argparse
import json
import runpy
from pathlib import Path

from player import PROOFS, _PublicRace, compact, quote

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_roads import _routes
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported

HERE = Path(__file__).resolve().parent
STUDY = runpy.run_path(str(HERE / "study.py"))
ARENA = STUDY["arena"]
SITE = 31


def proof(view):
    race = _PublicRace(view)
    race.initial = PROOFS["public_bank"](view, race.initial, view.legal_actions)
    routes = _routes(view, min(3, race.own.roads_left)).get(SITE, ())
    candidates = []
    for path in sorted(routes, key=lambda p: (len(p), p)):
        cost = tuple(
            s + len(path) * r
            for s, r in zip(
                PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"],
                PUBLIC_BUILD_COSTS["BUILD_ROAD"],
                strict=True,
            )
        )
        prefix = race._fund(race.initial, cost)
        if prefix is None:
            continue
        full = (
            *prefix,
            *(PlannedStep("BUILD_ROAD", e) for e in path),
            PlannedStep("BUILD_SETTLEMENT", SITE),
        )
        projected = race._play(race.initial, race.holder, full)
        if projected and any(
            b.vertex == SITE and b.owner == race.actor for b in projected[0].buildings
        ):
            candidates.append([compact(s) for s in full])
            break
    return {
        "roads_needed": min(map(len, routes), default=None),
        "funded_path": next(iter(candidates), None),
        "hand": list(view.hand),
        "points": view.own_victory_points,
        "ratios": race._ratios(view.buildings),
    }


def reconstruct():
    src = HERE.parents[1] / "v8-road-continuations/search/screen-games.jsonl.gz"
    stored = next(r for r in ARENA.read_rows(src) if r["board"] == 811361011)
    version = stored["root"]["version"]
    out = {}
    for arm, edge in (("stock", 7), ("roads", 39)):

        class Probe(PlannerPolicy):
            def __init__(self, forced):
                super().__init__()
                self.edge = forced
                self.stats = {}
                self.decisions = []
                self.origins = []

            def act(self, view):
                chosen = super().act(view)
                if 35 <= view.context.turn_number <= 43 and _context_supported(view):
                    self.origins.append(
                        {
                            "version": view.context.version,
                            "turn": view.context.turn_number,
                            "stock_action": [chosen.kind, chosen.target],
                            "proof": proof(view),
                            "forecast31": quote(view, SITE)
                            if view.context.version in (version, version + 1)
                            else None,
                        }
                    )
                if view.context.version == version:
                    assert chosen.kind == "BUILD_ROAD" and chosen.target == 7
                    return next(
                        a
                        for a in view.legal_actions
                        if a.kind == "BUILD_ROAD" and a.target == self.edge
                    )
                return chosen

        policy = Probe(edge)
        slot = {k: stored[k] for k in ARENA.SLOT}
        end, _, moves = ARENA.game(slot, policy)
        assert ARENA.result(end) == stored[arm]
        board = ARENA.ARENA["corrected_game"]().reset(slot["board"]).board
        out[arm] = {
            "origin": policy.origins,
            "outcome": STUDY["first_event"](moves, slot, stored["root"], SITE, board),
            "end": ARENA.result(end),
        }
    return {"slot": slot, "site": SITE, "root_version": version, "branches": out}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    x = reconstruct()
    dest = HERE / "edge39.json"
    if args.mode == "run":
        ARENA.dump(dest, x)
    else:
        assert ARENA.encode(json.loads(dest.read_bytes())) == ARENA.encode(x)
    for k, r in x["branches"].items():
        print(
            k,
            [
                (
                    m["turn"],
                    m["stock_action"],
                    m["proof"]["roads_needed"],
                    m["proof"]["funded_path"],
                )
                for m in r["origin"]
            ],
        )


if __name__ == "__main__":
    main()
