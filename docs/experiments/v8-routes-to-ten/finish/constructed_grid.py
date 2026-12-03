"""Exercise the playing policies on one native position with controlled tradeoffs."""

import argparse
import gzip
import json
from copy import deepcopy
from dataclasses import asdict
from itertools import product

from cards import HERE, MONOPOLY
from study import Probe
from witnesses import set_hand, setup

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker


def branch(env, policy):
    start = env.observe()
    moves = []
    for _ in range(30):
        view = env.observe()
        assert (
            view.context.turn_number == start.context.turn_number
            and view.player_id == start.player_id
        )
        action = policy.act(view)
        moves.append(asdict(action))
        result = env.step(action)
        assert not result.truncated
        if result.terminated or action.kind == "END_TURN":
            break
    else:
        raise ValueError("controlled turn did not resolve")
    return {"won_this_turn": result.winner == start.player_id, "moves": moves}


def run():
    base = setup(MONOPOLY)
    focal = base.observe().player_id
    for seat in range(4):
        set_hand(base, seat, (0, 0, 0, 0, 0))
    rows = []
    # One rival holds the entire ore pile and another holds one other type.
    # Cross each specified condition, regardless of the result at earlier cells.
    for wheat, ore, other, amount in product((1, 2), (2, 3), ("BRICK", "SHEEP", "WOOD"), (4, 6)):
        env = deepcopy(base)
        set_hand(env, focal, (0, 0, 0, wheat, 0))
        set_hand(env, (focal + 1) % 4, (0, 0, 0, 0, ore))
        set_hand(env, (focal + 2) % 4, tuple(amount if r == other else 0 for r in RESOURCES))
        env._refresh_actions()
        env.assert_resource_conservation()
        alt = Probe("extended")
        stock = branch(deepcopy(env), PlannerPolicy())
        extended = branch(env, alt)
        rows.append(
            {
                "own_wheat": wheat,
                "rival_ore": ore,
                "other_type": other,
                "other_cards": amount,
                "stock": stock,
                "extended": extended,
                "proof": alt.roots.get("extended"),
            }
        )
    return {
        "conditions": rows,
        "stock_winning_turns": sum(r["stock"]["won_this_turn"] for r in rows),
        "extended_winning_turns": sum(r["extended"]["won_this_turn"] for r in rows),
        "gained": sum(
            r["extended"]["won_this_turn"] and not r["stock"]["won_this_turn"] for r in rows
        ),
        "lost": sum(
            r["stock"]["won_this_turn"] and not r["extended"]["won_this_turn"] for r in rows
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["run", "check"])
    args = parser.parse_args()
    _configure_worker()
    report = run()
    s = json.dumps(report, indent=2) + "\n"
    path = HERE / "constructed-grid.json.gz"
    if args.op == "run":
        path.write_bytes(gzip.compress(s.encode(), mtime=0))
    else:
        assert s.encode() == gzip.decompress(path.read_bytes())
    print({k: v for k, v in report.items() if k != "conditions"})
