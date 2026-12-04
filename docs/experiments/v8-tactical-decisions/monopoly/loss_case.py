"""Which public payout scenarios could buy a point on the archived lost win?"""

import argparse
import json
from collections import Counter
from dataclasses import replace

from payout import HERE, MONO, WORLDS, samples
from study import ARENA, SLOT, native, records

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.race_to_ten import _PublicRace


class Reached(Exception):
    pass


def audit():
    rows = records(HERE / "archive-games.jsonl.gz")
    row = next(
        r for r in rows if r["stock"]["winner"] == r["seat"] != r["payout"]["winner"] and r["root"]
    )
    root = row["root"]

    class Capture(PlannerPolicy):
        def act(self, view):
            action = super().act(view)
            if view.context.version == root["version"]:
                assert action.kind == MONO and action.resource == root["stock"][1]
                self.view = view
                raise Reached
            return action

    cap = Capture()
    try:
        native({k: row[k] for k in SLOT}, cap)
    except Reached:
        pass
    view = cap.view
    assert list(view.hand) == root["hand"] and view.context.turn_number == root["turn"]
    race = _PublicRace(view)
    worlds = samples(view, race.initial)
    groups = {}
    for arm in ("stock", "selected"):
        resource = root[arm][1]
        idx = RESOURCES.index(resource)
        hist = Counter()
        for haul, bank in worlds:
            hand = list(view.hand)
            hand[idx] += haul[idx]
            state = replace(race.initial, hand=tuple(hand), bank_lower=bank, bank_upper=bank)
            after, holder, steps = race._turn(state, race.holder, frozenset())
            gain = race.points(after, holder) - view.own_victory_points
            path = tuple((s.kind, s.target, s.give, s.receive) for s in steps)
            hist[haul[idx], gain, path] += 1
        assert sum(hist.values()) == WORLDS
        assert (
            round(sum(k[1] * n for k, n in hist.items()) / WORLDS, 6)
            == root["options"][resource]["outcomes"]["score_now"]
        )
        groups[resource] = [
            {
                "haul": h,
                "points": g,
                "scenario_count": n,
                "plan": [
                    dict(zip(("kind", "target", "give", "receive"), s, strict=True)) for s in path
                ],
            }
            for (h, g, path), n in sorted(hist.items())
        ]
    return {
        "board": row["board"],
        "turn": root["turn"],
        "own_points": view.own_victory_points,
        "hand_before": view.hand,
        "ratios": race._ratios(view.buildings),
        "public_worlds": groups,
        "actual_chosen_haul": root["actual_haul_if_observed"],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    args = p.parse_args()
    result = audit()
    path = HERE / "loss-case.json"
    if args.mode == "run":
        ARENA["dump"](path, result)
    else:
        assert ARENA["encode"](result) == ARENA["encode"](json.loads(path.read_bytes()))
    print(result)
