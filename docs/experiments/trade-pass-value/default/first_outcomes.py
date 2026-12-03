"""Describe native outcomes after the first different offer in a matched game."""

from collections import Counter
import gzip
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent


def group():
    return {
        "assignments": 0,
        "focal_wins_sending": 0,
        "focal_wins_passing": 0,
        "recipient_wins_sending": 0,
        "recipient_wins_passing": 0,
        "first_paid_on_offer_turn": Counter(),
    }


def describe(rows, other):
    output = {"accepted": group(), "declined": group(), "identical": 0}
    for row in rows:
        sending, passing = (row["arms"][arm] for arm in ("learned", other))
        for offer, alternative in zip(sending["windows"], passing["windows"]):
            assert offer["prefix"] == alternative["prefix"] and offer["turn"] == alternative["turn"]
            if offer["sent"] == alternative["sent"]:
                continue
            assert offer["sent"] == offer["fallback"] and alternative["sent"] is None
            assert alternative["protected"] is None and offer["protected"] is None
            recipient = offer["sent"][0]
            counts = output["accepted" if offer["accepted"] else "declined"]
            counts["assignments"] += 1
            counts["focal_wins_sending"] += int(sending["won"])
            counts["focal_wins_passing"] += int(passing["won"])
            counts["recipient_wins_sending"] += int(sending["winner"] == recipient)
            counts["recipient_wins_passing"] += int(passing["winner"] == recipient)
            if offer["accepted"]:
                counts["first_paid_on_offer_turn"][offer.get("first_paid", "none")] += 1
            break
        else:
            assert sending["trace"] == passing["trace"] and sending["winner"] == passing["winner"]
            output["identical"] += 1
    return output


def main():
    rows = []
    for panel in ("confirmation", "replication"):
        with gzip.open(HERE / panel / "cases.jsonl.gz", "rt") as stream:
            rows.extend(map(json.loads, stream))
    assert len(rows) == len({(r["board"], r["seat"]) for r in rows}) == 768
    summary = json.loads((HERE / "combined/summary.json").read_bytes())["contrasts"]
    result = {}
    for other, direction in (("default", "learned_minus_default"), ("pass", "pass_minus_learned")):
        split = describe(rows, other)
        contrast = summary[direction]
        assert split["accepted"]["assignments"] == contrast["changes"]["accepted_on_sending_arm"]
        assert split["identical"] == contrast["changes"]["identical_terminal"]
        assert sum(split[key]["assignments"] for key in ("accepted", "declined")) == contrast["changes"]["n"]
        delta = sum(split[key]["focal_wins_sending"] - split[key]["focal_wins_passing"]
                    for key in ("accepted", "declined"))
        assert delta == (contrast["first_wins"] - contrast["second_wins"]) * (1 if other == "default" else -1)
        result["learned_sends_" + other + "_passes"] = split
    (HERE / "combined/first-outcomes.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
