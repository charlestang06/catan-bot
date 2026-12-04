"""Confirm completed named scoring actions with corrected native points and award flags."""

import json
from pathlib import Path
from unittest.mock import patch

from study import ARENA, one_game, read_journal

from tools.fast_paired_study import _configure_worker
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent


def verify(row, arm):
    record = row["arms"][arm]
    g = record["goal"]
    seat = row["seat"]
    witnessed = []

    class Confirm(ChanceTape):
        def step(self, driver, view, action):
            matched = (
                view.context.turn_number == g["due"]
                and view.player_id == seat
                and (action.kind, action.target) == (g["kind"], g["target"])
                and view.context.version > g["version"]
            )
            prior = driver.env._actual_vp()[seat] if matched else 0
            result = super().step(driver, view, action)
            if matched:
                after = driver.env._actual_vp()[seat]
                assert after - prior >= 1
                if action.kind == "BUILD_ROAD":
                    own_before = next(p for p in view.players if p.player_id == seat)
                    own_after = next(p for p in result.observation.players if p.player_id == seat)
                    assert not own_before.has_longest_road and own_after.has_longest_road
                    assert after - prior == 2
                witnessed.append(
                    {
                        "version": view.context.version,
                        "before_points": prior,
                        "after_points": after,
                        "move": action.kind,
                        "target": action.target,
                    }
                )
            return result

    assert g["completed"]
    with patch.dict(ARENA["run_game"].__globals__, {"ChanceTape": Confirm}):
        end, _, goal = one_game(row, arm)
    assert end["trace"] == record["trace"] and end["winner"] == record["winner"]
    assert goal == g and len(witnessed) == 1
    return {"board": row["board"], "arm": arm, "winner": end["winner"], **witnessed[0]}


def main():
    _configure_worker()
    archive = json.loads((HERE / "archive.json").read_text())
    checked = []
    for arm in ("stock", "hand", "follow"):
        if archive["arms"][arm]["goal"]["completed"]:
            checked.append(verify(archive, arm))
    screen, _ = read_journal(HERE / "screen-games.jsonl.gz")
    checked_kinds = set()
    for row in screen:
        goal = row["arms"]["follow"]["goal"]
        if goal and goal["completed"] and goal["kind"] not in checked_kinds:
            checked.append(verify(row, "follow"))
            checked_kinds.add(goal["kind"])
    ARENA["dump"](HERE / "native-checks.json", checked)
    print(f"Reproduced and checked {len(checked)} full scoring traces.")


if __name__ == "__main__":
    main()
