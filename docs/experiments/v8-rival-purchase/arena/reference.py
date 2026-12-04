"""Compare the new native collector with the archived game loop on two published boards."""

import argparse
import sys
from types import ModuleType
from unittest.mock import patch

import native

from colonist_rl.planner import PlannerPolicy


class ReferencePlayer:
    # The old arena inspects this string for its original protocol. The real release
    # policy retains its own identity and decides every offer and action.
    trade_identity = "protected-pricing+conditional-logit-road-dev-v1"

    def __init__(self):
        self.policy = PlannerPolicy()
        self.stats = {}
        self.decisions = []

    def act(self, view):
        return self.policy.act(view)

    def propose(self, view):
        return self.policy.propose(view)


def compare(slot):
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = ReferencePlayer
    with patch.dict(sys.modules, {"candidate": shim}):
        old, events = native.ARENA["run_game"](slot, "challenger")
    new = native.native_game(slot)
    assert old["rolls"] == new["rolls"]
    assert new["events"] == events
    assert old["trace"] == native.sha(native.encode(events))
    assert new["end"] == {k: old[k] for k in new["end"]}
    return {**slot, **new["end"], "events": len(events), "rolls": len(old["rolls"])}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    native.release()
    prior = native.read(native.EXP / "v8-destination-race/spending/repair-freeze.json")["schedule"][
        "screen"
    ]
    data = {
        "focal": PlannerPolicy().identity,
        "trader": PlannerPolicy().trade_identity,
        "games": [compare(s) for s in prior[:2]],
    }
    path = native.HERE / "reference.json"
    if args.mode == "run":
        native.dump(path, data)
    else:
        assert data == native.read(path)
    print("Identical native histories on", [r["board"] for r in data["games"]])


if __name__ == "__main__":
    main()
