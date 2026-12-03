"""Replay discordant discard sets on the original game's chance tape."""

import json
import runpy
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
AGENT = runpy.run_path(str(HERE.parent / "agent/audit.py"))


def play(slot, root, change):
    kept = root["alternative"]["hand"]
    first = root["version"]
    last = first + len(root["stock_discards"]) - 1
    steps = []
    award = None

    class Forced(PlannerPolicy):
        def act(self, view):
            move = super().act(view)
            if view.player_id != slot["seat"] or not first <= view.context.version <= last:
                return move
            assert move.kind == "DISCARD_RESOURCE" and view.context.turn_number == root["turn"]
            if not change:
                return move
            permitted = [
                action
                for action in view.legal_actions
                if view.hand[RESOURCES.index(action.resource)]
                > kept[RESOURCES.index(action.resource)]
            ]
            return move if move in permitted else permitted[0]

    class Observe(ChanceTape):
        def step(self, driver, view, action):
            nonlocal award
            result = super().step(driver, view, action)
            if view.player_id == slot["seat"] and view.context.version >= first:
                if view.context.version <= last:
                    assert action.kind == "DISCARD_RESOURCE"
                    steps.append(action.resource)
                    if view.context.version == last:
                        remaining = list(view.hand)
                        remaining[RESOURCES.index(action.resource)] -= 1
                        assert remaining == (kept if change else root["stock_retained"])
                me = next(p for p in view.players if p.player_id == slot["seat"])
                after = next(p for p in result.observation.players if p.player_id == slot["seat"])
                if not me.has_longest_road and after.has_longest_road and award is None:
                    award = {
                        "turn": view.context.turn_number,
                        "move": action.kind,
                        "target": action.target,
                    }
            return result

    runner = AGENT["ARENA"]["run_game"]
    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    with (
        patch.dict("sys.modules", {"candidate": stub}),
        patch.dict(runner.__globals__, {"PlannerPolicy": Forced, "ChanceTape": Observe}),
    ):
        result, events = runner(slot, "stock")
    assert len(steps) == len(root["stock_discards"])
    return result, events, steps, award


def main():
    _configure_worker()
    originals = AGENT["archived"]()[:32]
    saved = json.loads((HERE / "result.json").read_text())
    cases = []
    for row, original in zip(saved["boards"], originals, strict=True):
        root = row["discard"]
        if not root or not root["alternative"]:
            continue
        slot = {k: row[k] for k in ("board", "seat", "chance", "field", "layout")}
        result = {}
        histories = {}
        finals = {}
        for name in ("stock", "alternative"):
            end, events, steps, award = play(slot, root, name == "alternative")
            if name == "stock":
                assert AGENT["pack"](end) == AGENT["pack"](original["stock"])
            histories[name] = events
            finals[name] = end
            result[name] = {
                "discards": steps,
                "first_later_road_award": award,
                "winner": end["winner"],
                "final_points": end["points"],
                "same_turn_actions_after_discards": [
                    {
                        "kind": ev[4]["kind"],
                        "target": ev[4]["target"],
                        "give": ev[4]["give"],
                        "receive": ev[4]["receive"],
                    }
                    for ev in events
                    if ev[3] == "act"
                    and ev[2] == slot["seat"]
                    and ev[1] == root["turn"]
                    and ev[0] >= root["version"] + len(steps)
                ],
                "trace": end["trace"],
            }
        assert finals["stock"]["deck"] == finals["alternative"]["deck"]
        assert all(a == b for a, b in zip(finals["stock"]["rolls"], finals["alternative"]["rolls"]))
        left, right = next(
            (a, b) for a, b in zip(histories["stock"], histories["alternative"]) if a != b
        )
        assert left[:4] == right[:4] and left[1:4] == [root["turn"], slot["seat"], "act"]
        assert root["version"] <= left[0] < root["version"] + len(root["stock_discards"])
        assert left[4]["kind"] == right[4]["kind"] == "DISCARD_RESOURCE"
        cases.append({**slot, "first_changed_version": left[0], "arms": result})
    (HERE / "fork.json").write_text(json.dumps(cases, indent=2) + "\n")
    print(f"Verified {len(cases)} fixed-tape discordant discard fork(s)")


if __name__ == "__main__":
    main()
