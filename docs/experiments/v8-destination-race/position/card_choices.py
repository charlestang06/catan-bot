"""Cross the focal road and rival resource choice on the original deal and chance tape."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from study import ARENA, EDGES, H, load_case

HERE = Path(__file__).resolve().parent
RESOURCES = (("SHEEP", "SHEEP"), ("WOOD", "SHEEP"))


def continuation(snapshot, prefix, row, edge, resources):
    d, actor, tape = deepcopy(snapshot)
    events = prefix.copy()
    builds = []
    played = False
    for i in range(5000):
        v = H["menu"](d, actor, events) if i else d.view
        if i == 0:
            a = next(a for a in v.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
        else:
            a = actor.act(v) if v.player_id == row["seat"] else d.opponent_action()
        if v.context.turn_number == 45 and v.player_id == 3 and a.kind == "PLAY_YEAR_OF_PLENTY":
            assert not played
            natural = (a.resource, a.second_resource)
            assert natural == RESOURCES[EDGES.index(edge)]
            a = next(
                x
                for x in v.legal_actions
                if x.kind == a.kind and (x.resource, x.second_resource) == resources
            )
            played = True
        if a.kind in ("BUILD_SETTLEMENT", "BUILD_ROAD") and v.context.turn_number <= 45:
            builds.append([v.context.turn_number, v.player_id, a.kind, a.target])
        end = H["step"](d, tape, v, a, events)
        if end.truncated:
            raise RuntimeError("Incomplete replay")
        if end.terminated:
            assert played
            scores = list(d.env._actual_vp())
            assert scores[end.winner] >= 10
            return {
                "terminal": {
                    "winner": end.winner,
                    "turn": v.context.turn_number,
                    "points": scores,
                    "trace": ARENA["sha"](ARENA["encode"](events)),
                },
                "builds_through_turn45": builds,
            }
    raise RuntimeError("Incomplete replay")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    row = load_case()
    state, events = H["capture"](row)
    results = []
    for edge, arm in zip(EDGES, ("stock", "roads"), strict=True):
        for res in RESOURCES:
            out = continuation(state, events, row, edge, res)
            if res == RESOURCES[EDGES.index(edge)]:
                assert out["terminal"] == row[arm]
            results.append(
                {"edge": edge, "grant": res, "natural": res == RESOURCES[EDGES.index(edge)], **out}
            )
    dest = HERE / "card-choices.json"
    if a.mode == "run":
        ARENA["dump"](dest, results)
    else:
        assert ARENA["encode"](results) == ARENA["encode"](json.loads(dest.read_bytes()))
    print(
        [
            (r["edge"], r["grant"], r["terminal"]["winner"], r["builds_through_turn45"])
            for r in results
        ]
    )


if __name__ == "__main__":
    main()
