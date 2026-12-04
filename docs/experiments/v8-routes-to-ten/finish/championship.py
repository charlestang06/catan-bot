"""Describe the order of specific card plays, exchanges and championship scores."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = runpy.run_path(str(HERE.parents[1] / "v8-strategic-continuations/tournament.py"))


def analyze():
    source = PRIOR["AUDIT"]["SOURCE"]
    catalog, *games = map(json.loads, gzip.decompress(source.read_bytes()).splitlines())
    assert len(games) == len(catalog["games"]) == 105
    schedules = {}
    examples = []
    for game in games:
        _, starts, _ = PRIOR["AUDIT"]["trace"](game)
        for turn, (events, (points, _, won)) in enumerate(
            zip(PRIOR["turn_groups"](game["events"]), starts, strict=True)
        ):
            if not won and points < 5:
                continue
            seat = turn % 4 + 1
            group = "winning" if won else "other_five_plus"
            block = schedules.setdefault(group, {"turns": 0, "cards": {}})
            block["turns"] += 1
            scores = [
                i
                for i, e in enumerate(events)
                if len(e) > 1
                and e[1] == seat
                and (
                    e[0] in ("largest_army", "longest_road")
                    or (e[0] == "build" and e[2] in ("city", "settlement"))
                )
            ]
            roll = next((i for i, e in enumerate(events) if e[0] == "roll"), None)
            for i, e in enumerate(events):
                if e[0] != "play_dev" or e[1] != seat:
                    continue
                card = e[2]
                counts = block["cards"].setdefault(card, Counter())
                counts["plays"] += 1
                if not scores or max(scores) <= i:
                    continue
                last = scores[-1]
                counts["before_last_public_score"] += 1
                if roll is not None and roll < i:
                    counts["postroll_before_score"] += 1
                bank = [j for j in range(i + 1, last) if events[j][:3] == ["trade", seat, "bank"]]
                if bank:
                    counts["subsequent_bank_before_last_score"] += 1
                army = next(
                    (j for j in range(i + 1, last + 1) if events[j][:2] == ["largest_army", seat]),
                    None,
                )
                building_after = any(j > i and events[j][0] == "build" for j in scores)
                if building_after:
                    counts["subsequent_scoring_building"] += 1
                if army is not None and last > army:
                    counts["army_then_another_score"] += 1
                if won and (bank or (army is not None and last > army)):
                    examples.append(
                        {
                            "game": game["id"],
                            "seat": seat,
                            "start_visible": points,
                            "card": card,
                            "postroll": roll is not None and roll < i,
                            "phase_events": events[i : last + 1],
                        }
                    )
    return {"groups": schedules, "examples": examples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=["run", "check"])
    op = parser.parse_args().op
    result = analyze()
    path = HERE / "championship.json"
    raw = json.dumps(result, indent=2) + "\n"
    if op == "run":
        path.write_text(raw)
    else:
        assert raw == path.read_text()
    print(result["groups"]["winning"])
