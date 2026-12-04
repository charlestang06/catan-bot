"""Check game assignments against published layouts and recompute fresh paired results."""

import argparse
import gzip
import hashlib
import json
import runpy
from collections import Counter
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = "63b5c19e"
PREVIOUS = runpy.run_path(str(HERE.parent / "v8-road-continuations/audit.py"))
COMPARE = PREVIOUS["COMPARE"]
# Keep repaired and original spending assignments separate. Reused diagnostic boards
# never contribute a second time to the count of physically independent panels.
PANELS = {
    "roads": ("roads/freeze.json", "roads/", "roads", 811372, 811373),
    "two_site_roads": ("road-pairs/freeze.json", "road-pairs/", "roads", 811390, 811391),
    "spending_initial": ("spending/freeze.json", "spending/", "candidate", 811374, 811375),
    "spending_repaired": (
        "spending/repair-freeze.json",
        "spending/repair-",
        "candidate",
        811385,
        811386,
    ),
}


def read(path):
    return json.loads((HERE / path).read_bytes())


def claimant_ranking():
    """Count strict first-place predictions, retaining ties and zero-support cases."""
    panels = {}
    pooled = Counter()
    later = {"8_to_15": Counter(), "16_or_later": Counter(), "open_at_end": Counter()}
    for panel, path, key in (
        ("first", "forecast/holdout-predictions.jsonl.gz", "nine"),
        ("replication", "forecast-trades/fresh-predictions.jsonl.gz", "original"),
    ):
        counts = Counter()
        with gzip.open(HERE / path) as file:
            for row in map(json.loads, file):
                label = row["truth"]
                counts["projects"] += 1
                first = row["first"]
                probabilities = row[key]
                seats = [probabilities[i] + probabilities[i + 4] for i in range(4)]
                if label == 8:
                    counts["open"] += 1
                    if first is None:
                        later["open_at_end"]["projects"] += 1
                    else:
                        offset = first["offset"]
                        assert offset >= 8
                        group = later["8_to_15" if offset < 16 else "16_or_later"]
                        seat = (first["seat"] - row["seat"]) % 4
                        group["projects"] += 1
                        group["correct_seat_among_four"] += seats[seat] > max(
                            p for i, p in enumerate(seats) if i != seat
                        )
                        group["rival_closures"] += seat != 0
                    continue
                # Prediction journals store seats relative to the current actor.
                seat = label % 4
                assert (first["seat"] - row["seat"]) % 4 == seat and first["offset"] < 8
                assert (first["site"] != row["site"]) == (label >= 4)
                counts["closed"] += 1
                counts["correct_seat_among_four"] += seats[seat] > max(
                    p for i, p in enumerate(seats) if i != seat
                )
                if seat:
                    counts["rival_closures"] += 1
                    other = max(seats[i] for i in range(1, 4) if i != seat)
                    counts["correct_rival_among_three"] += seats[seat] > other
                    counts["rival_tied_for_first"] += seats[seat] == other
                    counts["rival_below_first"] += seats[seat] < other
        panels[panel] = dict(counts)
        pooled.update(counts)
    return {
        **panels,
        "combined": dict(pooled),
        "first_closure_after_forecast_window": {k: dict(v) for k, v in later.items()},
    }


def audit():
    history = PREVIOUS["previous_layouts"]
    with patch.dict(history.__globals__, {"PRIOR": BASE}):
        earlier = history()
    registered = set()
    chances = set()
    played = set()
    panels = {}
    summaries = {}

    def add(slots, domain, key):
        assert len(slots) % 8 == 0 and len(slots) >= 32
        assert [r["board"] for r in slots] == list(range(domain * 1000, domain * 1000 + len(slots)))
        assert Counter((r["field"], r["seat"]) for r in slots) == {
            (f, s): len(slots) // 8 for f in ("peers", "mixed") for s in range(4)
        }
        for r in slots:
            assert len(r["layout"]) == 64 and r["layout"] not in earlier | registered
            assert r["chance"] not in chances
            registered.add(r["layout"])
            chances.add(r["chance"])
        panels[key] = len(slots)

    manifest = read("forecast/assignments.json")["schedules"]
    observational = [
        ("forecast/development", 811370, manifest["development"], "native"),
        ("forecast/holdout", 811371, manifest["holdout"], "native"),
        (
            "forecast-trades/fresh",
            811388,
            read("forecast-trades/assignments.json")["schedule"],
            "native",
        ),
        (
            "spending/direct/collect",
            811382,
            read("spending/direct/freeze.json")["schedule"],
            "stock",
        ),
    ]
    for label, domain, slots, arm in observational:
        add(slots, domain, label)
        with gzip.open(HERE / (label + ".jsonl.gz")) as file:
            rows = list(map(json.loads, file))
        for r, s in zip(rows, slots, strict=True):
            assert all(r[k] == v for k, v in s.items())
            assert r[arm]["points"][r[arm]["winner"]] >= 10
            played.add(r["layout"])
    for lane, (freeze, prefix, arm, ds, dr) in PANELS.items():
        slots = read(freeze)["schedule"]
        advance = False
        for stage, domain in (("screen", ds), ("confirmation", dr)):
            add(slots[stage], domain, lane + "/" + stage)
            path = HERE / (prefix + stage + "-games.jsonl.gz")
            if stage == "confirmation" and not advance:
                assert not path.exists()
                continue
            raw = gzip.decompress(path.read_bytes())
            rows = list(map(json.loads, raw.splitlines()))
            for r, s in zip(rows, slots[stage], strict=True):
                assert all(r[k] == v for k, v in s.items())
                assert bool(r["root"]) == (r[arm]["trace"] != r["stock"]["trace"])
                played.add(r["layout"])
            groups = COMPARE(rows, lane, arm)
            g = groups["all"]
            advance = (
                g["changed_traces"] >= 4
                and g["gained"] - g["lost"] >= 2
                and all(groups[f]["delta_pp"] >= 0 for f in ("mixed", "peers"))
            )
            summaries[lane + "/" + stage] = {
                "groups": groups,
                "meets_screen_gate": advance,
                "digest": hashlib.sha256(raw).hexdigest(),
            }
    assert not read("calibration/summary.json")["action_screen_gate"]
    return {
        "pinned_revision": BASE,
        "older_published_layouts": len(earlier),
        "disjoint_assigned_layouts": len(registered),
        "played_distinct_layouts": len(played),
        "assignments": panels,
        "eight_turn_claimant_ranking": claimant_ranking(),
        "new_layouts_sha256": hashlib.sha256("".join(sorted(registered)).encode()).hexdigest(),
        "paired": summaries,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    result = audit()
    if a.mode == "run":
        (HERE / "scoreboard.json").write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert read("scoreboard.json") == result
    print(
        result["played_distinct_layouts"],
        [
            (k, v["groups"]["all"]["stock_wins"], v["groups"]["all"]["challenger_wins"])
            for k, v in result["paired"].items()
        ],
    )


if __name__ == "__main__":
    main()
