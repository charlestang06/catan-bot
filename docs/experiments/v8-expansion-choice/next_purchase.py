"""Reconstruct the next actual point purchase after each first shared decision fork."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
BUILDING = {"BUILD_SETTLEMENT", "BUILD_CITY"}


def next_purchase(game, turn, choice):
    moves = game["purchases"]
    index = moves.index([turn, choice["kind"], choice["target"]])
    for next_turn, kind, target in moves[index + 1:]:
        if kind in BUILDING:
            assert (next_turn - turn) % 4 == 0
            return {"wait": (next_turn - turn) // 4, "action": kind, "target": target}
    return None


def score(rows):
    forks = []
    observed = Counter()
    for row in rows:
        if not row["first_divergence"]:
            continue
        root = row["challenger"]["decisions"][0]
        fork = {"board": row["board"], "seat": row["seat"], "turn": root["turn"]}
        for arm, key in (("stock", "stock"), ("challenger", "selected")):
            choice = root[key]
            event = next_purchase(row[arm], root["turn"], choice)
            fork[arm] = {
                "choice": [choice["kind"], choice["target"]], "predicted_wait": choice["mean_wait"],
                "next_point_purchase": event, "won": row[arm]["winner"] == row["seat"],
            }
            if event:
                observed[arm] += 1
        forks.append(fork)
    common = [
        r for r in forks
        if r["stock"]["next_point_purchase"] and r["challenger"]["next_point_purchase"]
    ]
    comparisons = Counter()
    for r in common:
        a = r["stock"]["next_point_purchase"]["wait"]
        b = r["challenger"]["next_point_purchase"]["wait"]
        result = "faster" if a > b else "slower" if b > a else "equal"
        comparisons[result] += 1
    return {
        "first_forks": len(forks), "observed_next_builds": dict(observed),
        "both_observed": len(common), "challenger_wait_on_both_observed": dict(comparisons),
        "average_wait_when_both_observed": {
            arm: mean(r[arm]["next_point_purchase"]["wait"] for r in common) if common else None
            for arm in ("stock", "challenger")
        },
        "average_predicted_wait_all_forks": {
            arm: mean(r[arm]["predicted_wait"] for r in forks) if forks else None for arm in ("stock", "challenger")
        },
        "forks": forks,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    args = parser.parse_args()
    with gzip.open(HERE / f"{args.stage}-games.jsonl.gz", "rt") as file:
        result = score(map(json.loads, file))
    (HERE / f"{args.stage}-next-purchase.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "forks"}))
