"""Compare the declared resource's forecast with the subsequent native actions."""

import argparse
import json
from collections import Counter

from payout import HERE, MONO
from study import ARENA, records

BUILDS = {"BUILD_ROAD", "BUILD_CITY", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"}


def observed(action):
    return {k: action.get(k) for k in ("kind", "target", "give", "receive")}


def report(rows):
    cases = []
    for game in rows:
        root = game["root"]
        if not root:
            continue
        item = {
            "board": game["board"],
            "seat": game["seat"],
            "field": game["field"],
            "turn": root["turn"],
            "points": root["points"],
            "stock": root["stock"],
            "selected": root["selected"],
        }
        focal = game["seat"]
        for branch in ("stock", "payout"):
            label = root["stock" if branch == "stock" else "selected"]
            forecast = root["options"][label[1]] if label[0] == MONO else root["hold"]
            future = root["native_continuations"][branch]
            acts = [
                observed(a[4])
                for a in future
                if a[1] == root["turn"]
                and a[3] == "act"
                and a[4]["kind"] in BUILDS | {"MARITIME_TRADE"}
            ]
            next_acts = [
                observed(a[4])
                for a in future
                if a[1] > root["turn"]
                and a[3] == "act"
                and a[4]["kind"] in BUILDS | {"MARITIME_TRADE"}
            ]
            predicted = next(
                (
                    [a["kind"], a["target"]]
                    for a in forecast["most_frequent_now"]
                    if a["kind"] in BUILDS
                ),
                None,
            )
            bought = next(([a["kind"], a["target"]] for a in acts if a["kind"] in BUILDS), None)
            item[branch + "_delivery"] = {
                "mean_haul": forecast["mean_haul"],
                "mean_points_now": forecast["outcomes"]["score_now"],
                "mean_points_next": forecast["outcomes"]["score_next"],
                "modal_projected_first_purchase": predicted,
                "actual_first_purchase": bought,
                "modal_next_action_sequence": forecast["most_frequent_now"],
                "immediate_actions": acts,
                "next_spending_actions": next_acts,
                "won": game[branch]["winner"] == focal,
            }
        item["collected_if_observed"] = root["actual_haul_if_observed"]
        cases.append(item)
    return {
        "changed": len(cases),
        "smaller_expected_haul_selected": sum(
            r["stock"][0] == MONO
            and r["payout_delivery"]["mean_haul"] < r["stock_delivery"]["mean_haul"]
            for r in cases
        ),
        "actual_haul_observed": sum(r["collected_if_observed"] is not None for r in cases),
        "predicted_first_purchase": sum(
            r["payout_delivery"]["modal_projected_first_purchase"] is not None for r in cases
        ),
        "exact_first_purchase_delivered": sum(
            r["payout_delivery"]["modal_projected_first_purchase"] is not None
            and r["payout_delivery"]["modal_projected_first_purchase"]
            == r["payout_delivery"]["actual_first_purchase"]
            for r in cases
        ),
        "realized_purchase_types": dict(
            Counter(
                r["payout_delivery"]["actual_first_purchase"][0]
                for r in cases
                if r["payout_delivery"]["actual_first_purchase"]
            )
        ),
        "cases": cases,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    args = p.parse_args()
    stages = ["screen", "archive"]
    if (HERE / "confirmation-games.jsonl.gz").exists():
        stages.append("confirmation")
    total = {stage: report(records(HERE / (stage + "-games.jsonl.gz"))) for stage in stages}
    path = HERE / "delivery.json"
    if args.mode == "run":
        ARENA["dump"](path, total)
    else:
        assert total == json.loads(path.read_bytes())
    print({k: {s: v for s, v in value.items() if s != "cases"} for k, value in total.items()})
