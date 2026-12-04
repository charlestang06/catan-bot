"""Price the archived neighboring pair when retaining the already connected target is allowed."""

import argparse
import json
import sys
from pathlib import Path

from player_pair import HERE, PairRoad, after_road, prices

sys.path.insert(0, str(HERE.parent / "roads"))
from anchor_futures import BASE, SLOT, original

from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.settlement_sites import connected_settlement_sites


def calculate():
    old = original()
    version = old["root"]["version"]
    slot = {k: old[k] for k in SLOT}

    class Probe(PairRoad):
        def __init__(self):
            super().__init__(shadow=True, only_version=version)
            self.case = None

        def act(self, view):
            action = super().act(view)
            if view.context.version == version:
                assert action.target == 7 and self.destination_plan.target == 30
                assert 30 in connected_settlement_sites(
                    view.board, view.buildings, view.roads, view.player_id
                )
                assert self.menus[-1]["pairs"] == []
                race = _PublicRace(view)
                values = {}
                for edge, first, second in ((7, 30, 31), (39, 31, 30)):
                    pick = next(
                        a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge
                    )
                    post = after_road(view, race._project_root(pick))
                    values[str(edge)] = prices(
                        post, {"site": first, "route": [edge]}, {"site": second}
                    )
                self.case = {
                    "prices": values,
                    "actual_rule_choice": self.menus[-1]["selected"],
                    "compatible": values["7"]["compatible"],
                    "difference": values["39"]["value"] - values["7"]["value"],
                }
                assert not self.case["compatible"] and not values["39"]["compatible"]
                assert not any(v["both_funded_by_six"] for v in values.values())
            return action

    probe = Probe()
    raw, _, _ = BASE["game"](slot, probe)
    assert BASE["result"](raw) == old["stock"] and probe.case
    return {**slot, "version": version, "known_stock_outcome": BASE["result"](raw), **probe.case}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    result = calculate()
    file = Path(__file__).resolve().parent / "existing-site.json"
    if args.mode == "run":
        BASE["dump"](file, result)
    else:
        assert BASE["encode"](result) == BASE["encode"](json.loads(file.read_bytes()))
    print({e: r["value"] for e, r in result["prices"].items()})


if __name__ == "__main__":
    main()
