"""Freeze one conditional purchase comparison before observing its outcomes.

On 811303033, preserve the completed-funding award edge 60 and its handoff of
settlement 48 to v8. Reproduce all actions and proposals through turn 58/v236.
At v237 the control uses its native remembered-site controller. The intervention
chooses paid road 65 at v237 then settlement 48 on the next native menu.
After that it immediately releases all decisions to the same controller. Both
branches retain normal trade proposals. Stop if a required action is absent or
any intervening offer interrupts the two purchases. Compare the original tape
and two continuations keyed (811348, 811303033, i), i in {1,2}, switching only
indexed dice and steals beginning at v237. The shuffled deck stays fixed.
These are three paired continuations of one selected position.
"""

import argparse
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
FOLLOW = runpy.run_path(str(HERE / "study.py"))
ROADS = FOLLOW["roads"]
Remember = FOLLOW["CompletedWithSite"]
BOARD, TURN, VERSION = 811303033, 58, 237
TARGET = 48
FORCED = (("BUILD_ROAD", 65), ("BUILD_SETTLEMENT", TARGET))
FUTURES = (0, 1, 2)
DOMAIN = 811348
OUTPUT = HERE / "city-or-site.json"


class BuildTheSite(Remember):
    def __init__(self):
        super().__init__()
        self.forced = []

    def act(self, view):
        index = len(self.forced)
        if index == len(FORCED) or view.context.version < VERSION:
            return super().act(view)
        expected = FORCED[index]
        matches = [a for a in view.legal_actions if (a.kind, a.target) == expected]
        if (
            view.context.turn_number != TURN
            or view.context.version != VERSION + index
            or not matches
        ):
            evidence = {
                "expected_action": expected,
                "expected_version": VERSION + index,
                "actual_version": view.context.version,
                "turn": view.context.turn_number,
                "context": view.context.kind,
                "hand": view.hand,
                "native_menu": [[a.kind, a.target] for a in view.legal_actions],
            }
            raise ValueError("Purchase unavailable: " + json.dumps(evidence))
        self.forced.append((view.context.version, expected))
        return matches[0]


def load():
    original = next(
        r
        for r in ROADS.read_rows(HERE / "independent-games.jsonl.gz")
        if r["board"] == BOARD and r["future"] == 0
    )
    assert original["road"] == 60 and original["site"] == TARGET
    return original, {k: original[k] for k in ROADS.SLOT}


def one(slot, site, seed):
    actor = BuildTheSite() if site else Remember()
    actions_at_turn = []
    owner = slot["seat"]
    arena = ROADS.ARENA

    class Receipts(arena["ChanceTape"]):
        def step(self, driver, view, action):
            measured = (
                view.context.turn_number == TURN
                and view.context.version >= VERSION
                and view.player_id == owner
            )
            if measured:
                before_points = driver.env._actual_vp()[owner]
                before_hand = list(view.hand)
            result = super().step(driver, view, action)
            if measured:
                actions_at_turn.append(
                    {
                        "version": view.context.version,
                        "action": action.kind,
                        "target": action.target,
                        "give": list(action.give) if any(action.give) else None,
                        "receive": list(action.receive) if any(action.receive) else None,
                        "points_before": before_points,
                        "points_after": driver.env._actual_vp()[owner],
                        "hand_before": before_hand,
                        "hand_after": list(driver.env._hand(owner)),
                        "target_48_owned": any(
                            b.owner == owner and b.vertex == TARGET
                            for b in result.observation.buildings
                        ),
                    }
                )
            return result

    with patch.dict(arena, {"ChanceTape": Receipts}):
        end, actions, records = ROADS.game(
            slot, actor, (VERSION, seed) if seed is not None else None
        )
    assert len(actor.decisions) == 1 and (
        actor.decisions[0]["selected"],
        actor.decisions[0]["target"],
    ) == (60, TARGET)
    root = actor.decisions[0]["version"]
    settlements = [
        (r["version"], r["turn"], r["target"])
        for r in records
        if r["version"] > root and r["actor"] == owner and r["move"] == "BUILD_SETTLEMENT"
    ]
    if site:
        assert actor.forced == [(VERSION, FORCED[0]), (VERSION + 1, FORCED[1])]
        assert (
            settlements[0] == (VERSION + 1, TURN, TARGET) and actions_at_turn[1]["target_48_owned"]
        )
    after = (
        next(
            r
            for r in actions_at_turn
            if r["action"] == "BUILD_SETTLEMENT" and r["target"] == TARGET
        )
        if site
        else next(r for r in actions_at_turn if r["action"] == "BUILD_CITY" and r["target"] == 19)
    )
    assert actions_at_turn[0]["version"] == VERSION
    # The same labelled action is used on each future up through this pre-roll purchase.
    expected = FORCED if site else (("MARITIME_TRADE", None), ("BUILD_CITY", 19))
    assert [(t["action"], t["target"]) for t in actions_at_turn[:2]] == list(expected)
    if not site:
        assert actions_at_turn[0]["give"] == [0, 4, 0, 0, 0] and actions_at_turn[0]["receive"] == [
            0,
            0,
            0,
            1,
            0,
        ]
    prefix = [e for e in actions if e[0] < VERSION]
    return (
        {
            "prefix_sha256": ROADS.sha(ROADS.encode(prefix)),
            "deck_sha256": end["deck"],
            "turn_58": actions_at_turn,
            "points_after_purchase": after["points_after"],
            "settlements_after_award": settlements,
            "end": ROADS.result(end),
            "root_version": root,
        },
        actions,
        end["rolls"],
    )


def compare(index):
    source, slot = load()
    seed = ROADS.ARENA["_key"](DOMAIN, BOARD, index) if index else None
    city, ce, cd = one(slot, False, seed)
    site, se, sd = one(slot, True, seed)
    assert (
        city["prefix_sha256"] == site["prefix_sha256"]
        and city["deck_sha256"] == site["deck_sha256"]
    )
    assert city["turn_58"][0]["hand_before"] == site["turn_58"][0]["hand_before"]
    assert (
        city["points_after_purchase"]
        == site["points_after_purchase"]
        == city["turn_58"][0]["points_before"] + 1
    )
    assert city["root_version"] == site["root_version"] == source["root_version"]
    assert all(a == b for a, b in zip(cd, sd))
    first = next((a, b) for a, b in zip(ce, se) if a != b)
    assert first[0][:4] == first[1][:4] == [VERSION, TURN, slot["seat"], "act"]
    if index == 0:
        assert city["end"] == {k: source["remember"][k] for k in city["end"]}
    return {
        "future": index,
        "post_decision_seed": seed,
        "stock_city": city,
        "forced_site": site,
        "overlap_native_dice": min(len(cd), len(sd)),
        "focal_delta": int(site["end"]["winner"] == slot["seat"])
        - int(city["end"]["winner"] == slot["seat"]),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    _, slot = load()
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        cases = list(pool.map(compare, FUTURES))
    assert len({r["stock_city"]["prefix_sha256"] for r in cases}) == 1
    assert len({r["stock_city"]["deck_sha256"] for r in cases}) == 1
    pairs = {}
    for key, rows in (("original", cases[:1]), ("new_futures", cases[1:])):
        pairs[key] = {
            "pairs": len(rows),
            "city_wins": sum(r["stock_city"]["end"]["winner"] == slot["seat"] for r in rows),
            "site_wins": sum(r["forced_site"]["end"]["winner"] == slot["seat"] for r in rows),
            "gained": sum(r["focal_delta"] > 0 for r in rows),
            "lost": sum(r["focal_delta"] < 0 for r in rows),
        }
    out = {
        "board": slot,
        "source_revision": "262e7104",
        "source_sha256": ROADS.sha(Path(__file__).read_bytes()),
        "groups": pairs,
        "futures": cases,
    }
    if args.mode == "run":
        ROADS.dump(OUTPUT, out)
    else:
        assert ROADS.encode(out) == ROADS.encode(json.loads(OUTPUT.read_bytes()))
    print(pairs, flush=True)


if __name__ == "__main__":
    main()
