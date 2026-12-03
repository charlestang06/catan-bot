"""Verify saved panels and independently replay each first divergent public menu."""
import argparse
import gzip
import json
from collections import Counter, defaultdict

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from learned_trade import FEATURES, HumanChoiceRanker, offer_key
from ranking import ComparisonRanker, safe_menu
from run import ARMS, HERE, frozen, run_pair, summary, terms


def verify(panel, repeat_first=False):
    out = HERE / panel
    with gzip.open(out / "cases.jsonl.gz", "rt") as stream:
        rows = [json.loads(line) for line in stream]
    saved = json.loads((out / "summary.json").read_text())
    # JSON stringifies integer keys in the price-size histograms.
    assert json.loads(json.dumps(summary(rows))) == saved
    manifest = frozen()
    masses = {int(size): n for size, n in manifest["development_size_masses"].items()}
    assignments = {(int(b), slot["seat"]): (v["layout"], slot) for b, v in manifest["boards"].items()
                   if v["panel"] == panel for slot in v["slots"]}
    assert len(rows) == len(assignments) and {(r["board"], r["seat"]) for r in rows} == set(assignments)
    first = None
    changed = 0
    acceptance = Counter()
    at_split = defaultdict(Counter)
    for row in rows:
        layout, slot = assignments[row["board"], row["seat"]]
        assert (row["layout"],row["clockwise"],row["chance"]) == (layout,slot["clockwise"],slot["chance"])
        assert row["common_rolls_checked"] > 0 and len(row["setup"]) == 16
        record = row["first_change"]
        if record is None:
            assert row["arms"]["learned"]["trace"] == row["arms"]["size_prior"]["trace"]
            continue
        changed += 1
        left, right = (record["offers"][arm] for arm in ARMS)
        acceptance["both" if left["accepted"] and right["accepted"] else "learned_only" if left["accepted"]
                   else "size_prior_only" if right["accepted"] else "neither"] += 1
        for arm, offer in record["offers"].items():
            at_split[arm]["accepted"] += int(offer["accepted"])
            at_split[arm]["newly_funded_spend"] += int(offer["first_spend"] in offer["newly_legal"])
        view = view_from_dict(record["observation"])
        assert (view.context.turn_number,view.player_id) == (record["turn"],row["seat"])
        offers, features = safe_menu(view)
        scores = features @ np.asarray(HumanChoiceRanker.load().weights)
        detail = {}
        for arm in ARMS:
            ranking = ComparisonRanker(arm, masses)
            chosen = ranking.fallback(view)
            ranking.verify_frozen()
            offer = record["offers"][arm]
            assert offer_key(chosen) == terms(offer)
            assert offer["extra"] and offer["trace_before"] == record["trace_before"]
            entry = ranking.entries[record["turn"]]
            assert {str(k): n for k, n in entry.by_size.items()} == record["eligible_by_size"]
            index = offers.index(chosen)
            detail[arm] = {"recipient": chosen.recipient, "give": dict((r,n) for r,n in zip(RESOURCES,chosen.give) if n),
                           "receive": dict((r,n) for r,n in zip(RESOURCES,chosen.receive) if n),
                           "accepted": offer["accepted"], "first_spend": offer["first_spend"],
                           "newly_legal": offer["newly_legal"], "focal_won": row["arms"][arm]["won"],
                           "logit": float(scores[index]), "features": dict(zip(FEATURES, features[index].tolist()))}
        if first is None:
            first = {"board": row["board"], "zero_based_seat": row["seat"], "turn": record["turn"],
                     "hand": dict(zip(RESOURCES, view.hand)), "eligible_by_size": record["eligible_by_size"],
                     "arms": detail}
    assert changed == saved["first_change_games"]
    if repeat_first and first:
        row = next(r for r in rows if r["board"] == first["board"] and r["seat"] == first["zero_based_seat"])
        slot = assignments[row["board"],row["seat"]][1]
        repeat = json.loads(json.dumps(run_pair((row["board"],slot))))
        for arm in ARMS:
            del repeat["arms"][arm]["latencies"], row["arms"][arm]["latencies"]
        assert repeat == row, "repeated full trace, offers, timings-excluded metrics or outcome changed"
    return {"assignments": len(rows), "verified_first_divergences": changed, "first_change_acceptance": dict(acceptance),
            "first_change_outcomes": dict(at_split), "first_changed_example": first}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat-first", action="store_true")
    args = parser.parse_args()
    for panel in ("smoke", "panel"):
        report = verify(panel, args.repeat_first)
        dest = HERE / panel / "first-offers.json"
        dest.write_text(json.dumps(report, indent=2) + "\n")
        print(panel, report["assignments"], "assignments verified")
