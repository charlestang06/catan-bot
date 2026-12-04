"""Replay earlier purchases that displaced a connected settlement and quote the resulting race."""

import argparse
import json
import runpy
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from player import quote

from colonist_rl.planner import PlannerPolicy
from colonist_rl.settlement_sites import settlement_exclusion

HERE = Path(__file__).resolve().parent
STUDY = runpy.run_path(str(HERE / "study.py"))
ARENA = STUDY["arena"]
PurchaseActor = import_module("chooser").PurchaseActor


def capture(row, arm):
    slot = {k: row[k] for k in ARENA.SLOT}
    version, turn, seat = row["root"]["version"], row["root"]["turn"], slot["seat"]
    target = row["root"]["stock"][1]
    assert row["root"]["stock"][0] == "BUILD_SETTLEMENT"
    origin = {}

    class Observer(ARENA.ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            if (
                view.player_id == seat
                and view.context.turn_number == turn
                and view.context.version >= version
            ):
                if view.context.version == version:
                    origin["root"] = {
                        "hand": list(view.hand),
                        "action": [action.kind, action.target],
                        "risk": quote(view, target),
                        "legal_builds_here": any(
                            a.kind == "BUILD_SETTLEMENT" and a.target == target
                            for a in view.legal_actions
                        ),
                    }
                if action.kind == "END_TURN":
                    closed = target in settlement_exclusion(view.board, view.buildings)
                    origin["pass"] = {
                        "hand": list(view.hand),
                        "closed": closed,
                        "points": view.own_victory_points,
                        "risk": None
                        if closed
                        else quote(replace(view, legal_actions=(action,)), target),
                    }
            return super().step(driver, view, action)

    policy = PlannerPolicy() if arm == "stock" else PurchaseActor()
    with patch.dict(ARENA.ARENA, {"ChanceTape": Observer}):
        result, _, events = ARENA.game(slot, policy, native_stock=arm == "stock")
    assert (
        ARENA.result(result) == row[arm]
        and "pass" in origin
        and origin["root"]["legal_builds_here"]
    )
    board = ARENA.ARENA["corrected_game"]().reset(slot["board"]).board
    return {
        **origin,
        "target": target,
        "settlement": STUDY["first_event"](events, slot, row["root"], target, board),
        "terminal": ARENA.result(result),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    src = HERE.parents[1] / "v8-road-continuations/purchases/screen-games.jsonl.gz"
    cases = [r for r in ARENA.read_rows(src) if r["root"]]
    out = []
    for r in cases:
        out.append(
            {
                "board": r["board"],
                "seat": r["seat"],
                "turn": r["root"]["turn"],
                **{arm: capture(r, arm) for arm in ("stock", "candidate")},
            }
        )
    dest = HERE / "prior-positions.json"
    if args.mode == "run":
        ARENA.dump(dest, out)
    else:
        assert ARENA.encode(out) == ARENA.encode(json.loads(dest.read_bytes()))
    for x in out:
        alt = x["candidate"]
        print(
            x["board"],
            alt["target"],
            alt["pass"]["risk"] and alt["pass"]["risk"]["rival_first"],
            alt["settlement"],
        )


if __name__ == "__main__":
    main()
