"""Replay both original award-edge choices on board 811260029 through the winning move."""

import argparse
import json
from unittest.mock import patch

import study

BOARD = 811260029
COMMON_SITES = [(2, 22), (4, 2), (20, 52)]
LATER_SITES = {"stock": [(40, 24)], "terminal": [(56, 24), (60, 26)]}


def replay():
    row = next(r for r in study.read("screen") if r["board"] == BOARD)
    slot = {k: row[k] for k in ("board", "chance", "field", "layout", "seat")}
    root_version = row["terminal"]["root"]["version"]
    branches = {}
    tapes = {}
    prefixes = {}
    for arm in ("stock", "terminal"):
        # The winning route had just one enforced step. Fail if any subsequent
        # choice ever asks the intervention to follow up on that route.
        with patch.object(study.TerminalRoute, "continue_route") as follow:
            end, events, actions, tapes[arm] = study.game(slot, arm)
            follow.assert_not_called()
        outcome = {k: end[k] for k in ("trace", "turn", "winner", "points")}
        assert outcome == {k: row[arm][k] for k in outcome}
        assert study.sha(study.encode(actions)) == end["trace"]
        award = next(e for e in events if e[0] == root_version)
        assert award[1:] == [36, "BUILD_ROAD", 34 if arm == "stock" else 30, 6]
        prefixes[arm] = [a for a in actions if a[0] < root_version]
        sites = [
            {"turn": turn, "vertex": move["target"], "version": version}
            for version, turn, seat, tag, move in actions
            if seat == slot["seat"] and tag == "act" and move["kind"] == "BUILD_SETTLEMENT"
        ]
        assert [(s["turn"], s["vertex"]) for s in sites] == COMMON_SITES + LATER_SITES[arm]
        branches[arm] = {
            **outcome,
            "focal_settlements": sites,
            "focal_purchases_and_card_plays_from_award": [
                {"version": v, "turn": t, "action": kind, "target": target, "points_after": score}
                for v, t, kind, target, score in events
                if v >= root_version and kind.startswith(("BUILD_", "BUY_", "PLAY_"))
            ],
        }
        if arm == "terminal":
            route = end["root"]
            assert route["steps"] == (("BUILD_ROAD", 30),) and end["stats"]["fired"] == 1
            branches[arm]["enforced_steps"] = [list(s) for s in route["steps"]]
            branches[arm]["followthrough_calls"] = follow.call_count
    assert prefixes["stock"] == prefixes["terminal"]
    (deck, stock_rolls), (other_deck, terminal_rolls) = tapes["stock"], tapes["terminal"]
    assert deck == other_deck and stock_rolls == terminal_rolls[: len(stock_rolls)]
    return {**slot, "deck_sha256": deck, "root_version": root_version, "branches": branches}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("run", "check"))
    phase = parser.parse_args().phase
    result = replay()
    path = study.HERE / "award-edge-case.json"
    if phase == "run":
        study.ARENA["dump"](path, result)
    else:
        assert result == json.loads(path.read_bytes())
    print(f"Verified board {BOARD} against both archived game traces.")
