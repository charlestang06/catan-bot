"""Verify expanded recipe ordering against the exact previous four-candidate implementation."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType

from colonist_rl.multi_plan_policy import recipe_placement
from colonist_rl.planner.opening_position_value import opening_slate, setup_stage
from tools.joint_strategy_match import new_match, play_setup


STOCK_REVISION = "d8ce45fa"
STOCK_PATH = "src/colonist_rl/planner/opening_position_value.py"
DEVELOPMENT_BOARDS = (271911, 271912)


def stock_module():
    source = subprocess.check_output(["git", "show", f"{STOCK_REVISION}:{STOCK_PATH}"], text=True)
    name = "colonist_rl.planner._previous_slate_for_verification"
    stock = ModuleType(name)
    stock.__package__ = "colonist_rl.planner"
    sys.modules[name] = stock
    exec(compile(source, STOCK_PATH, "exec"), stock.__dict__)
    return stock


def verify():
    stock = stock_module()
    totals = {"boards": list(DEVELOPMENT_BOARDS), "stock_revision": STOCK_REVISION,
              "menus": 0, "entries": 0, "nonmember_tied_scores": 0, "seat_stage": []}
    for board in DEVELOPMENT_BOARDS:
        for seat in range(4):
            driver = new_match(board, seat, "hybrid")
            def placement(view, raw):
                stage = setup_stage(view)
                if stage is None:
                    return raw
                former = stock.opening_slate(view, raw)
                ordinary = opening_slate(view, raw)
                pool = opening_slate(view, raw, include_remaining=True)
                assert ordinary == pool[:4]
                assert len(pool) == len(view.legal_actions)
                assert {id(c.action) for c in pool} == {id(a) for a in view.legal_actions}
                for old, new in zip(former, ordinary, strict=True):
                    assert old.action is new.action
                    assert old.features == new.features and old.recipe_score == new.recipe_score
                # Forcing each action as incumbent in the untouched function
                # exposes its full feature vector and recipe score before pruning.
                recovered = {action: stock.opening_slate(view, action)[0] for action in view.legal_actions}
                for entry in pool:
                    previous = recovered[entry.action]
                    assert entry.action is previous.action
                    assert entry.features == previous.features
                    assert entry.recipe_score == previous.recipe_score
                used = {c.action for c in ordinary}
                available = [recovered[a] for a in view.legal_actions if a not in used]
                expected = sorted(available, key=lambda c: c.recipe_score, reverse=True)
                assert all(a.action is b.action for a,b in zip(expected,pool[4:],strict=True))
                assert max(c.recipe_score for c in ordinary) == max(c.recipe_score for c in pool)
                ties = len(expected) - len({c.recipe_score for c in expected})
                totals["menus"] += 1
                totals["entries"] += len(pool)
                totals["nonmember_tied_scores"] += ties
                totals["seat_stage"].append([board,seat+1,stage,len(pool),ties])
                return recipe_placement(view, raw)
            play_setup(driver, placement)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    result = verify()
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
