"""Track both settlement sites across the fresh two-purchase change on 811410070."""

import argparse
import json
from dataclasses import asdict

import native
import study

from colonist_rl.planner.rival_response import RivalResponsePlanner


def observe():
    slots = native.read(native.HERE / "assignments.json")["schedule"]["screen"]
    stocks = native.read_rows(native.HERE / "screen-stock.jsonl.gz")
    games = native.read_rows(native.HERE / "screen-games.jsonl.gz")
    i = next(i for i, r in enumerate(games) if r["board"] == 811410070)
    slot, stock, scored = slots[i], stocks[i], games[i]
    decisions = []

    class Observer(RivalResponsePlanner):
        def act(self, view):
            choice = super().act(view)
            if self.last_change:
                decisions.append(
                    {
                        **self.last_change,
                        "hand": view.hand,
                        "next_road_or_site": choice.target,
                        "pricing": asdict(self._destinations.last_decision),
                    }
                )
            return choice

    candidate = json.loads(native.encode(native.native_game(slot, actor=Observer())))
    assert scored["combined"]["trace"] == candidate["end"]["trace"] and len(decisions) == 2
    root = scored["combined"]["root"]
    old, new = root["stock_event"][1]["target"], root["decision"]["site"]
    board = native.ARENA["corrected_game"]().reset(slot["board"]).board

    def after(raw):
        return {
            "end": raw["end"],
            "first_control": {
                str(s): study.endpoint(
                    slot, raw, {"version": root["version"], "turn": root["turn"], "site": s}, board
                )["site"]
                for s in (old, new)
            },
            "subsequent_focal_settlements_and_cities": [
                [e[1], e[4]["kind"], e[4]["target"]]
                for e in raw["events"]
                if e[0] >= root["version"]
                and e[2] == slot["seat"]
                and e[3] == "act"
                and e[4]["kind"] in ("BUILD_SETTLEMENT", "BUILD_CITY")
            ],
        }

    return {
        **slot,
        "first_public_hand_and_pricing": decisions,
        "stock": after(stock),
        "combined": after(candidate),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    native.release()
    assert study.identity() == native.read(native.HERE / "freeze.json")
    row = observe()
    path = native.HERE / "site3.json"
    if args.mode == "run":
        native.dump(path, row)
    else:
        assert native.encode(row) == native.encode(native.read(path))
    print(row["stock"]["first_control"], row["combined"]["first_control"], flush=True)


if __name__ == "__main__":
    main()
