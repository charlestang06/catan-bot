"""Describe the next two visible points after public midgame turn starts in Champs D1."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
AUDIT = runpy.run_path(str(HERE.parents[1] / "v8-mid-late-priorities/championship/audit.py"))
SEATS = AUDIT["SEATS"]


def route(events):
    if any(e == "award_lost" for e in events):
        return "recovered_after_losing_award"
    return "+".join(events)


def trace(row):
    events = row["events"]
    first = AUDIT["SETUP_BOUNDARY"](events)
    assert first is not None
    buildings = Counter(dict.fromkeys(SEATS, 2))
    holders = {}
    entries = {}
    turn = 0
    start = True
    for index in range(first, len(events)):
        event = events[index]
        scores = AUDIT["public_scores"](buildings, holders)
        if start:
            seat = turn % 4 + 1
            value = scores[seat - 1]
            if value in (4, 5, 6) and (seat, value) not in entries:
                peak = max(scores[s - 1] for s in SEATS if s != seat)
                entries[seat, value] = {"turn": turn, "gains": [], "distance": None, "rival": peak}
            start = False
        kind = event[0]
        if kind == "end":
            turn += 1
            start = True
            continue
        if kind == "build" and event[2] in ("city", "settlement"):
            actor = event[1]
            buildings[actor] += 1
            action = event[2]
        elif kind in AUDIT["AWARDS"]:
            holders[kind] = event[1]
            action = kind
        else:
            continue
        now = AUDIT["public_scores"](buildings, holders)
        for (seat, value), entry in entries.items():
            if entry["distance"] is not None:
                continue
            change = now[seat - 1] - scores[seat - 1]
            if change == 0:
                continue
            entry["gains"].append("award_lost" if change < 0 else action)
            if now[seat - 1] >= value + 2:
                assert (turn - entry["turn"]) % 4 == 0
                entry["distance"] = (turn - entry["turn"]) // 4
    return [
        (
            value,
            seat == row["winner"],
            route(e["gains"]) if e["distance"] is not None else None,
            e["distance"],
            e["rival"],
        )
        for (seat, value), e in entries.items()
    ]


def run():
    catalog, *games = map(json.loads, gzip.decompress(AUDIT["SOURCE"].read_bytes()).splitlines())
    assert len(catalog["games"]) == len(games) == 105
    entries = [entry for row in games for entry in trace(row)]
    result = {}
    for score in (4, 5, 6):
        for cohort in ("all", "winner", "rival_at_seven_or_more", "all_rivals_below_seven"):
            pool = [
                (r, t)
                for v, w, r, t, rival in entries
                if v == score
                and (
                    cohort == "all"
                    or cohort == "winner"
                    and w
                    or cohort == "rival_at_seven_or_more"
                    and rival >= 7
                    or cohort == "all_rivals_below_seven"
                    and rival < 7
                )
            ]
            hits = [t for _, t in pool if t is not None]
            result[f"{score}_{cohort}"] = {
                "seat_starts": len(pool),
                "reached_two_more_visible": len(hits),
                "finished_same_turn": hits.count(0),
                "within_three_subsequent_own_turns": sum(t <= 3 for t in hits),
                "median_own_turns_if_reached": median(hits),
                "routes": dict(Counter(r or "game_ended_before_two_more" for r, _ in pool)),
            }
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("run", "check"))
    args = cli.parse_args()
    values = run()
    path = HERE / "human-routes.json"
    if args.mode == "run":
        path.write_text(json.dumps(values, indent=2, sort_keys=True) + "\n")
    else:
        assert values == json.loads(path.read_bytes())
    print(json.dumps(values))
