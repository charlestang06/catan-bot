"""Materialize frozen interventions using only the baseline's setup transcript."""

import argparse
from pathlib import Path


def paper_choice(row):
    seat = row["seat"]
    tr = row["paper"]
    seq = tr["setup"]
    if seat == seq[14][0]:
        assert seq[14][4] is not None
        return seq[14][2] != seq[14][4], None
    if seat != seq[6][0]:
        return False, None
    moves = seq[6:10]
    assert [m[0] for m in moves] == [seat] * 4
    assert [m[1] for m in moves] == ["BUILD_SETTLEMENT", "BUILD_ROAD"] * 2
    a, road_a, b, road_b = [m[2] for m in moves]
    board = tr["board"]

    def road_grant(vertex):
        types = {
            t["resource"] for t, vs in zip(board["tiles"], board["tile_vertices"]) if vertex in vs
        }
        return {"WOOD", "BRICK"} <= types

    if road_grant(a) and not road_grant(b):
        return True, [b, road_b, a, road_a]
    return False, None


def manifest(template, block):
    board = block["binding"]["board"]
    assert board in template["boards"] and block["binding"]["paper"] == {}
    config = {"apply": True, "seats": [], "four": {}}
    for row in block["rows"]:
        changed, targets = paper_choice(row)
        if changed:
            config["seats"].append(row["seat"])
        if targets:
            config["four"][str(row["seat"])] = targets
    return dict(template, boards=[board], paper={str(board): config})


if __name__ == "__main__":
    from colonist_rl.v9_research import read, run

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    template = read(args.recording / "manifest.json")["spec"]
    index = read(args.recording / "results.json")["artifacts"]
    for board in template["boards"]:
        key = index[f"observed/{board}"]
        plan = manifest(template, read(args.cache / (key + ".json")))
        if plan["paper"][str(board)]["seats"]:
            run(plan, args.output / str(board), cache=args.cache)
