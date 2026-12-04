"""Replay both branches of each changed purchase on the fresh screen."""

import argparse
import json
from unittest.mock import patch

from chooser import PurchaseActor
from experiment import HERE, ROADS

from colonist_rl.planner import PlannerPolicy


def branch(slot, root, active, expected):
    turn, version, seat = root["turn"], root["version"], slot["seat"]
    snapshots = []
    at_root_holder = None

    class Observe(ROADS.ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            nonlocal at_root_holder
            if view.context.version == version:
                at_root_holder = next(
                    (p.player_id for p in view.players if p.has_longest_road), None
                )
            if (
                action.kind == "END_TURN"
                and view.player_id == seat
                and turn <= view.context.turn_number <= turn + 8
            ):
                snapshots.append(
                    {
                        "turn": view.context.turn_number,
                        "points": view.own_victory_points,
                        "hand": list(view.hand),
                        "award": view.players[seat].has_longest_road,
                    }
                )
            return super().step(driver, view, action)

    actor = PurchaseActor() if active else PlannerPolicy()
    with patch.dict(ROADS.ARENA, {"ChanceTape": Observe}):
        end, actions, events = ROADS.game(slot, actor, native_stock=not active)
    assert ROADS.result(end) == expected
    if active:
        assert actor.choice.root == root
    assert [s["turn"] for s in snapshots] == [turn, turn + 4, turn + 8]
    builds = [r for r in events if r["version"] >= version and r["actor"] == seat]
    owner = at_root_holder
    transfers = []
    for r in events:
        if r["version"] >= version and r["holder"] != owner:
            transfers.append(
                {
                    "turn": r["turn"],
                    "actor": r["actor"],
                    "action": r["move"],
                    "target": r["target"],
                    "from": owner,
                    "to": r["holder"],
                }
            )
            owner = r["holder"]
    return {
        "end": expected,
        "end_of_own_turns": snapshots,
        "purchases": [v for v in end["purchases"] if v[0] >= turn],
        "starting_award": at_root_holder,
        "award_transfers": transfers,
        "final_holder": owner,
        "settlements_after_decision": [
            [r["turn"], r["target"]] for r in builds if r["move"] == "BUILD_SETTLEMENT"
        ],
        "winning_action": actions[-1],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    src = HERE / "screen-games.jsonl.gz"
    cases = []
    for r in ROADS.read_rows(src):
        if not r["root"]:
            continue
        slot = {k: r[k] for k in ROADS.SLOT}
        cases.append(
            {
                **slot,
                "root": r["root"]["version"],
                "stock": branch(slot, r["root"], False, r["stock"]),
                "candidate": branch(slot, r["root"], True, r["candidate"]),
            }
        )
    result = {"panel_sha256": ROADS.sha(src.read_bytes()), "changed_games": cases}
    path = HERE / "switch-delivery.json"
    if args.mode == "run":
        ROADS.dump(path, result)
    else:
        assert ROADS.encode(result) == ROADS.encode(json.loads(path.read_bytes()))
    print(
        [
            (
                r["board"],
                [[s["points"] for s in r[k]["end_of_own_turns"]] for k in ("stock", "candidate")],
            )
            for r in cases
        ]
    )


if __name__ == "__main__":
    main()
