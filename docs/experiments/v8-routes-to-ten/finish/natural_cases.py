"""Expose the actual stock actions on turns where a card certificate fired."""

import argparse
import gzip
import json

from study import ARENA, HERE, SLOT, play

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker


def cases():
    output = []
    for name in ("motivating", "fresh", "archive", "near-miss"):
        with gzip.open(HERE / (name + "-boards.jsonl.gz"), "rt") as f:
            for row in map(json.loads, f):
                alternative = row["extended"]
                root = alternative["root"]
                if not root:
                    continue
                slot = {k: row[k] for k in SLOT}
                baseline, events = play(slot, PlannerPolicy())
                assert baseline["trace"] == row["stock"]["trace"]
                actions = [e for e in events if e[0] >= root["version"] and e[1] == root["turn"]]
                assert ARENA["encode"](actions[0][4]) == ARENA["encode"](root["stock"])
                output.append(
                    {
                        **slot,
                        "group": name,
                        "root": root,
                        "stock_terminal_turn": baseline["turn"],
                        "stock_actions_until_end_of_turn": actions,
                        "alternative_terminal_turn": alternative["turn"],
                        "alternative_actions": alternative["native_actions"],
                        "winner_under_stock": baseline["winner"],
                    }
                )
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["run", "check"])
    args = parser.parse_args()
    _configure_worker()
    report = cases()
    raw = json.dumps(report, indent=2) + "\n"
    path = HERE / "natural-cases.json"
    if args.op == "run":
        path.write_text(raw)
    else:
        assert raw == path.read_text()
    print(len(report), "natural card turns")
