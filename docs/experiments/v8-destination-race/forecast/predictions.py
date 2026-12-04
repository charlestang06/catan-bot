"""Cross-check two native histories and generate detached public predictions."""

import argparse
import gzip
import json

import numpy as np
from capture import ARENA, HERE, STAGES
from race import predict

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.settlement_arrival import forecast_settlement_arrival


def records(file):
    with gzip.open(file, "rt") as stream:
        return list(map(json.loads, stream))


def rel(p, seat):
    order = [(seat + i) % 4 for i in range(4)]
    return [p["exact"][i] for i in order] + [p["adjacent"][i] for i in order] + [p["open"]]


def row(board, whole):
    seat = board["seat"]
    assert whole["board"] == board["board"] and all(
        whole[k] == board["native"][k] for k in ("turn", "trace", "winner")
    )
    actions = {v: (kind, site) for v, kind, site in whole["focal_actions"]}
    data = []
    for p in board["projects"]:
        target = p["site"]
        payload = {**p["view"], "board": board["public_board"]}
        view = view_from_dict(
            {"format": "colonist-rl.observation", "version": 1, "observation": payload}
        )
        v, t = view.context.version, view.context.turn_number
        adjacent = {x for e in view.board.edges if target in e for x in e if x != target}
        event = next(
            (e for e in whole["settlements"] if e[0] >= v and e[3] in adjacent | {target}), None
        )
        receipt = (
            {"seat": event[2], "site": event[3], "offset": event[1] - t, "version": event[0]}
            if event
            else None
        )
        assert receipt == p["first"]
        out = predict(view, target)
        nine = rel(out, seat)
        assert (
            min(nine) >= 0
            and np.isclose(sum(nine), 1)
            and np.isclose(sum(out["first_at_offset"]), 1 - out["open"])
        )
        kind, dest = actions[v]
        old = None
        if kind == "BUILD_ROAD" and p["route"] and dest == p["route"][0]:
            road = next(a for a in view.legal_actions if a.kind == kind and a.target == dest)
            proj = forecast_settlement_arrival(view, road, site=target, route=p["route"])
            old = None if proj is None else proj.by_two_own_turns
        observed = (
            8
            if not receipt or receipt["offset"] >= 8
            else (receipt["seat"] - seat) % 4 + (4 if receipt["site"] != target else 0)
        )
        data.append(
            {
                "board": board["board"],
                "field": board["field"],
                "seat": seat,
                "site": target,
                "turn": t,
                "version": v,
                "source": p["enrollment"],
                "first": receipt,
                "end_offset": p["terminal_offset"],
                "truth": observed,
                "roads": len(p["route"]),
                "rival_roads": p["contest"][0],
                "contest": p["contest"][1],
                "default_move": [kind, dest],
                "legacy_own": old,
                "nine": nine,
                "turn_mass": out["first_at_offset"],
            }
        )
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--stage", choices=STAGES, default="development")
    a = p.parse_args()
    data = []
    for b, s in zip(
        records(HERE / (a.stage + ".jsonl.gz")),
        records(HERE / (a.stage + "-actions.jsonl.gz")),
        strict=True,
    ):
        data.extend(row(b, s))
    output = HERE / (a.stage + "-predictions.jsonl.gz")
    if a.mode == "run":
        output.write_bytes(
            gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in data), mtime=0)
        )
    assert data == records(output)
    print(a.stage, len(data), flush=True)


if __name__ == "__main__":
    main()
