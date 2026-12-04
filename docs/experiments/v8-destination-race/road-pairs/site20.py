"""Replay the rival who built vertex 20 on the stock branch and see its exact alternatives."""

import argparse
import json
import sys
from pathlib import Path
from unittest.mock import patch

from player_pair import HERE, PairRoad

sys.path.insert(0, str(HERE.parent / "roads"))
from anchor_futures import ARENA, BASE, SLOT, first_rival

from colonist_rl.planner.road_continuation import _distances


def branch(row, active):
    slot = {k: row[k] for k in SLOT}
    focal = PairRoad(shadow=not active)
    v = row["root"]["version"]
    opponent = 2
    observations = []

    class Capture(ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            if (
                view.context.version >= v
                and view.context.turn_number <= 24
                and view.player_id == opponent
            ):
                distance = _distances(view, view.roads, 3).get(20)
                observations.append(
                    {
                        "turn": view.context.turn_number,
                        "action": action.kind,
                        "target": action.target,
                        "hand": list(view.hand),
                        "roads_to20": distance,
                        "legal_settlements": [
                            a.target for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT"
                        ],
                        "legal_roads": [
                            a.target for a in view.legal_actions if a.kind == "BUILD_ROAD"
                        ],
                    }
                )
            return super().step(driver, view, action)

    with patch.dict(ARENA, {"ChanceTape": Capture}):
        raw, events, _ = BASE["game"](slot, focal)
    assert BASE["result"](raw) == row["roads" if active else "stock"]
    return {"seat2_actions": observations, "result": BASE["result"](raw)}, events


def run():
    source = next(
        row
        for row in BASE["read_rows"](HERE / "screen-games.jsonl.gz")
        if row["board"] == 811390015
    )
    x, a = branch(source, False)
    y, b = branch(source, True)
    root = source["root"]
    board = ARENA["corrected_game"]().reset(source["board"]).board
    return {
        "board": source["board"],
        "version": root["version"],
        "focal_seat": source["seat"],
        "paid_edges": {str(e): list(board.edges[e]) for e in (root["stock"], root["selected"])},
        "first_different_opponent_decision": first_rival(a, b, root["version"], source["seat"]),
        "stock": x,
        "roads": y,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    out = run()
    f = Path(__file__).resolve().parent / "site20.json"
    if a.mode == "run":
        BASE["dump"](f, out)
    else:
        assert BASE["encode"](out) == BASE["encode"](json.loads(f.read_bytes()))
    print(out["first_different_opponent_decision"])
    print(
        {
            name: [
                (e["turn"], e["action"], e["target"], e["roads_to20"])
                for e in out[name]["seat2_actions"]
            ]
            for name in ("stock", "roads")
        }
    )


if __name__ == "__main__":
    main()
