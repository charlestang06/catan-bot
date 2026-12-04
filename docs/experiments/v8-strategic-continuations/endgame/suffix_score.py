"""Compare projected and realized changes at the paired alternate-future roots."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from check import horizon

HERE = Path(__file__).resolve().parent


def compare(rows, forks):
    index = {r["board"]: r for r in rows}
    aggregates = {}
    results = []
    for f in forks:
        seat = f["seat"]
        root = index[f["board"]]["arms"][f["arm"]]["root"]
        raw, alt = f["stock"], f["alternative"]
        assert f["version"] == root["version"] and seat == root["actor"]
        before, after = [root[i]["winner_share"] for i in ("stock", "selected")]
        projected_own = after[seat] - before[seat]
        projected_danger = sum(after) - after[seat] - (sum(before) - before[seat])
        next_turn = horizon(root)
        focal_gain = int(alt["winner"] == seat) - int(raw["winner"] == seat)

        raw_loss_before_next = raw["winner"] != seat and raw["turn"] < next_turn
        alt_loss_before_next = alt["winner"] != seat and alt["turn"] < next_turn
        gained_turn = int(raw_loss_before_next) - int(alt_loss_before_next)
        label = {
            "origin": root["origin"],
            "board": f["board"],
            "repeat": f["repeat"],
            "projected_focal_finish_delta": round(projected_own, 4),
            "projected_any_rival_finish_delta": round(projected_danger, 4),
            "realized_focal_win_delta": focal_gain,
            "realized_next_turn_survival_delta": gained_turn,
            "stock_winner": raw["winner"],
            "changed_winner": alt["winner"],
        }
        results.append(label)
        for key in ("all", root["origin"]):
            c = aggregates.setdefault(key, Counter())
            c["pairs"] += 1
            c["gained_win"] += focal_gain > 0
            c["lost_win"] += focal_gain < 0
            c["bought_turn"] += gained_turn > 0
            c["lost_turn"] += gained_turn < 0
            c["gained_either"] += focal_gain > 0 or gained_turn > 0
            c["lost_either"] += focal_gain < 0 or gained_turn < 0
            if projected_own > 1e-7:
                c["predicted_own_improved"] += 1
                c["predicted_own_improved_won_extra"] += focal_gain > 0
                c["predicted_own_improved_lost_win"] += focal_gain < 0
            if projected_danger < -1e-7:
                c["predicted_danger_reduced"] += 1
                c["predicted_danger_reduced_bought_turn"] += gained_turn > 0
                c["predicted_danger_reduced_lost_turn"] += gained_turn < 0
    return {"counts": aggregates, "comparisons": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", default="screen", choices=("screen", "confirmation"))
    args = p.parse_args()
    rows = list(
        map(
            json.loads,
            gzip.decompress((HERE / (args.stage + "-games.jsonl.gz")).read_bytes()).splitlines(),
        )
    )
    forks = json.loads((HERE / (args.stage + "-suffixes.json")).read_text())
    result = compare(rows, forks)
    (HERE / (args.stage + "-suffix-score.json")).write_text(json.dumps(result, indent=2) + "\n")
    print(result["counts"])
