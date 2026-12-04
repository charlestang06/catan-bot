"""Score conditional spending quotes against native purchases at distinct board roots."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def summarize(rows):
    first = []
    for r in rows:
        if not r["observed"]:
            continue
        menu = r["observed"][0]
        option = max(menu["offers"], key=lambda o: o["deferred_forecast"]["rival_first"])
        f = option["deferred_forecast"]
        outcome = option["natural_outcome"]
        seat = r["seat"]
        first.append(
            {
                "board": r["board"],
                "seat": seat,
                "turn": menu["turn"],
                "site": option["site"],
                "stock": menu["stock"],
                "hypothetical_stock_route": menu["stock_route"],
                "probabilities": {
                    "focal_exact": f["own_exact"],
                    "focal_adjacent": f["own_adjacent"],
                    "rival_exact": f["rival_exact"],
                    "rival_adjacent": f["rival_adjacent"],
                    "open": f["open"],
                },
                "rival_first": f["rival_first"],
                "largest_rival": max(
                    (q for q in range(4) if q != seat),
                    key=lambda q: f["exact"][q] + f["adjacent"][q],
                ),
                "outcome": outcome,
                "actual_rival": bool(outcome["within_eight"].startswith("rival")),
                "stock_actually_closed_in_same_turn": bool(
                    outcome["first"] and outcome["first"][0] == menu["turn"]
                ),
            }
        )
    groups = {}
    for name, subset in (
        ("first_per_board", first),
        (
            "actually_left_open_that_turn",
            [x for x in first if not x["stock_actually_closed_in_same_turn"]],
        ),
    ):
        n = len(subset)
        groups[name] = {
            "positions": n,
            "actual_endpoints": dict(Counter(x["outcome"]["within_eight"] for x in subset)),
            "rival_predicted": sum(x["rival_first"] for x in subset) / n if n else None,
            "rival_observed": sum(x["actual_rival"] for x in subset) / n if n else None,
            "rival_brier": sum((x["rival_first"] - x["actual_rival"]) ** 2 for x in subset) / n
            if n
            else None,
            "most_likely_rival_correct": sum(
                x["largest_rival"] == x["outcome"]["first"][2] for x in subset if x["actual_rival"]
            ),
        }
    switches = []
    for r in rows:
        if not r["root"]:
            continue
        root = r["root"]
        option = next(o for o in root["offers"] if o["site"] == root["selected"])
        switches.append(
            {
                "board": r["board"],
                "field": r["field"],
                "seat": r["seat"],
                "turn": root["turn"],
                "remembered": root["remembered"],
                "stock": root["stock"],
                "took": option["path"],
                "denial_probability": option["deferred_forecast"]["rival_first"],
                "displaced_destination_risk": option["stock_site_deferred"]["rival_first"]
                if option["stock_site_deferred"]
                else None,
                "stock_first": r["timeline"]["stock"]["site"],
                "candidate_first": r["timeline"]["candidate"]["site"],
                "stock_winner": r["stock"]["winner"],
                "new_winner": r["candidate"]["winner"],
            }
        )
    return {"first_per_board": first, "summary": groups, "switches": switches}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    stages = {}
    for stage in (
        "screen",
        "confirmation",
        "repair-reused",
        "repair-screen",
        "repair-confirmation",
    ):
        path = HERE / f"{stage}-games.jsonl.gz"
        if path.exists():
            stages[stage] = summarize(
                list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
            )
    dest = HERE / "observations.json"
    if args.mode == "run":
        dest.write_text(json.dumps(stages, indent=2) + "\n")
    else:
        assert stages == json.loads(dest.read_bytes())
    print({k: v["summary"] for k, v in stages.items()})


if __name__ == "__main__":
    main()
