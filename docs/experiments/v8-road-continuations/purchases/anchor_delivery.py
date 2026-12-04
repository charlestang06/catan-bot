"""Compare the two-turn forecast to what each paid branch delivered on the recorded tapes."""

import argparse
import json
import runpy
from pathlib import Path
from unittest.mock import patch

from experiment import HERE, PRIOR, ROADS, pin

CASE = runpy.run_path(str(PRIOR / "followthrough/city_or_site.py"))


def branch(slot, index, force, expected):
    actor = CASE["BuildTheSite"]() if force else CASE["Remember"]()
    snapshots = []
    purchases = []
    seat = slot["seat"]
    turn = CASE["TURN"]
    version = CASE["VERSION"]
    stop = turn + 8

    class Receipts(ROADS.ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            if (
                view.player_id == seat
                and turn <= view.context.turn_number <= stop
                and view.context.version >= version
            ):
                if action.kind == "END_TURN":
                    snapshots.append(
                        {
                            "turn": view.context.turn_number,
                            "points": view.own_victory_points,
                            "award": view.players[seat].has_longest_road,
                            "hand": list(view.hand),
                        }
                    )
                if action.kind in {
                    "BUILD_CITY",
                    "BUILD_SETTLEMENT",
                    "BUILD_ROAD",
                    "BUY_DEVELOPMENT_CARD",
                    "MARITIME_TRADE",
                    "PLAY_KNIGHT_CARD",
                }:
                    purchases.append(
                        {
                            "turn": view.context.turn_number,
                            "action": action.kind,
                            "target": action.target,
                            "give": list(action.give) if any(action.give) else None,
                            "receive": list(action.receive) if any(action.receive) else None,
                        }
                    )
            return super().step(driver, view, action)

    seed = ROADS.ARENA["_key"](CASE["DOMAIN"], slot["board"], index) if index else None
    with patch.dict(ROADS.ARENA, {"ChanceTape": Receipts}):
        end, _, _ = ROADS.game(slot, actor, (version, seed) if seed else None)
    assert ROADS.result(end) == expected and [s["turn"] for s in snapshots] == [
        turn,
        turn + 4,
        stop,
    ]
    return {"end": expected, "end_of_own_turn": snapshots, "purchases": purchases}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    assert pin() == json.loads((HERE / "freeze.json").read_bytes())["source"]
    anchor = json.loads((HERE / "anchor.json").read_bytes())
    evals = anchor["details"]
    chosen = evals["stock_estimate"]
    alternative = next(
        o for o in evals["offers"] if o["route"] == [["BUILD_ROAD", 65], ["BUILD_SETTLEMENT", 48]]
    )
    provenance = json.loads((PRIOR / "followthrough/city-or-site.json").read_bytes())
    slot = provenance["board"]
    rows = []
    for example in provenance["futures"]:
        i = example["future"]
        rows.append(
            {
                "future": i,
                "city": branch(slot, i, False, example["stock_city"]["end"]),
                "settlement": branch(slot, i, True, example["forced_site"]["end"]),
            }
        )
    report = {
        "board": slot,
        "source": ROADS.sha(Path(__file__).read_bytes()),
        "forecasts": {"city": chosen, "settlement": alternative},
        "replayed": rows,
    }
    path = HERE / "anchor-delivery.json"
    if args.mode == "run":
        ROADS.dump(path, report)
    else:
        assert report == json.loads(path.read_bytes())
    for r in rows:
        print(
            r["future"],
            {a: [s["points"] for s in r[a]["end_of_own_turn"]] for a in ("city", "settlement")},
        )


if __name__ == "__main__":
    main()
