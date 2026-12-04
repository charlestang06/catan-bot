"""Summarize which same-hand choices the measured player actually encountered."""

import argparse
import json
from collections import Counter, defaultdict

from experiment import HERE, ROADS


def group(rows):
    menus = [o for r in rows for o in r["opportunities"]]
    roots = [r for r in rows if r["root"]]
    combinations = Counter()
    sites_in_memory = 0
    for menu in menus:
        choices = menu["offers"]
        labels = {item["family"] for item in choices}
        combinations[", ".join(sorted(labels))] += 1
        sites_in_memory += any(
            c["family"] == "road_settlement" and c["route"][-1][1] == menu["remembered"]
            for c in choices
        )
    switches = defaultdict(lambda: {"changed": 0, "gained": 0, "lost": 0})
    reversals = []
    for row in roots:
        root = row["root"]
        selected = root["selected"]
        name = root["stock_family"] + " to " + selected["family"]
        s = switches[name]
        s["changed"] += 1
        delta = int(row["candidate"]["winner"] == row["seat"]) - int(
            row["stock"]["winner"] == row["seat"]
        )
        s["gained"] += delta > 0
        s["lost"] += delta < 0
        if delta:
            reversals.append(
                {
                    "board": row["board"],
                    "field": row["field"],
                    "turn": root["turn"],
                    "own": root["own_points"],
                    "stock_family": root["stock_family"],
                    "stock_projected_route": root["stock_projected_steps"],
                    "alternative_family": selected["family"],
                    "alternative_native_delivery": row["delivered"],
                    "forecast_advantage": root["margin"],
                    "gained": delta > 0,
                    "lost": delta < 0,
                    "stock_finish": row["stock"]["turn"],
                    "candidate_finish": row["candidate"]["turn"],
                }
            )
    return {
        "boards": len({r["layout"] for r in rows}),
        "paired_histories": len(rows),
        "different_boards_with_choice": len({r["layout"] for r in rows if r["opportunities"]}),
        "comparison_menus": len(menus),
        "available_families": dict(combinations),
        "road_to_remembered_site_available": sites_in_memory,
        "switched_families": dict(switches),
        "focal_winner_reversals": reversals,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    report = {}
    for stage in ("screen", "confirmation", "forks"):
        path = HERE / (stage + "-games.jsonl.gz")
        if path.exists():
            report[stage] = group(ROADS.read_rows(path))
    dest = HERE / "opportunities.json"
    if args.mode == "run":
        ROADS.dump(dest, report)
    else:
        assert report == json.loads(dest.read_bytes())
    print({k: (v["boards"], v["comparison_menus"]) for k, v in report.items()})


if __name__ == "__main__":
    main()
