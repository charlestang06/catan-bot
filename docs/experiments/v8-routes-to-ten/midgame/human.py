"""Measure what happened after the second visible point in championship games."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
PRIOR = runpy.run_path(str(HERE.parents[1] / "v8-strategic-continuations/midgame/human_routes.py"))
AUDIT = PRIOR["AUDIT"]


def game(row):
    buildings = Counter(dict.fromkeys(range(1, 5), 2))
    holders = {}
    entries = {}
    turn = 0
    first = True
    events = row["events"]
    for i in range(AUDIT["SETUP_BOUNDARY"](events), len(events)):
        e = events[i]
        before = AUDIT["public_scores"](buildings, holders)
        if first:
            seat = turn % 4 + 1
            value = before[seat - 1]
            if value in (4, 5, 6) and (seat, value) not in entries:
                entries[seat, value] = {"start_turn": turn, "first": None, "gains": []}
            first = False
        if e[0] == "end":
            turn += 1
            first = True
            continue
        if e[0] == "build" and e[2] in ("settlement", "city"):
            buildings[e[1]] += 1
            gain = e[2]
        elif e[0] in AUDIT["AWARDS"]:
            holders[e[0]] = e[1]
            gain = e[0]
        else:
            continue
        after = AUDIT["public_scores"](buildings, holders)
        for (seat, initial), item in entries.items():
            idx = seat - 1
            if item["first"] is not None:
                if item["next_point_turn"] is None and after[idx] > item["arrived_score"]:
                    item["next_point_turn"] = turn
                if item["direct_award"] and holders[item["direct_award"]] != seat:
                    item["award_later_changed_holder"] = True
                continue
            if after[idx] == before[idx]:
                continue
            item["gains"].append(gain if after[idx] > before[idx] else "award_lost")
            if after[idx] < initial + 2:
                continue
            kinds = item["gains"]
            direct = kinds[0] if len(kinds) == 1 and kinds[0] in AUDIT["AWARDS"] else None
            family = direct or (
                "buildings" if all(k in ("city", "settlement") for k in kinds) else "mixed"
            )
            item.update(
                first=i,
                arrived_turn=turn,
                arrived_score=after[idx],
                class_name=family,
                direct_award=direct,
                award_later_changed_holder=False,
                next_point_turn=None,
                rival_peak=max(n for j, n in enumerate(after) if j != idx),
            )
    corroborate = sorted(
        (s, w, rule if rule else "", t if t is not None else -1)
        for s, w, rule, t, _ in PRIOR["trace"](row)
    )
    records = []
    for (seat, initial), r in entries.items():
        r.update(game=row["id"], seat=seat, start_score=initial, won=seat == row["winner"])
        records.append(r)
    recreated = sorted(
        (
            r["start_score"],
            r["won"],
            PRIOR["route"](r["gains"]) if r["first"] is not None else "",
            (r["arrived_turn"] - r["start_turn"]) // 4 if r["first"] is not None else -1,
        )
        for r in records
    )
    assert corroborate == recreated
    return records


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("run", "check"))
    mode = cli.parse_args().phase
    catalog, *games = map(json.loads, gzip.decompress(AUDIT["SOURCE"].read_bytes()).splitlines())
    assert len(games) == len(catalog["games"]) == 105
    rows = [r for g in games for r in game(g)]
    result = {}
    for score in (4, 5, 6):
        group = [r for r in rows if r["start_score"] == score]
        classes = {}
        for family in ("buildings", "longest_road", "largest_army", "mixed"):
            part = [r for r in group if r.get("class_name") == family]
            clocks = [(r["arrived_turn"] - r["start_turn"]) // 4 for r in part]
            nxt = [
                (r["next_point_turn"] - r["arrived_turn"]) // 4
                for r in part
                if r["next_point_turn"] is not None
            ]
            classes[family] = {
                "seats": len(part),
                "eventual_wins": sum(r["won"] for r in part),
                "reached_next_visible_point": len(nxt),
                "median_to_two": median(clocks) if clocks else None,
                "median_to_next_if_reached": median(nxt) if nxt else None,
                "award_later_changed_holder": sum(r["award_later_changed_holder"] for r in part),
            }
        result[str(score)] = {
            "seat_starts": len(group),
            "game_ended_before_two": sum(r["first"] is None for r in group),
            "routes": classes,
        }
    examples = []
    for family, win in (("longest_road", False), ("buildings", True)):
        r = next(
            r
            for r in rows
            if r["start_score"] == 5
            and r.get("class_name") == family
            and r["won"] == win
            and not r["award_later_changed_holder"]
        )
        examples.append(r)
    doc = {"championship_games": len(games), "by_score": result, "illustrations": examples}
    path = HERE / "human-continuation.json"
    if mode == "run":
        path.write_text(json.dumps(doc, indent=2) + "\n")
    else:
        assert json.loads(path.read_bytes()) == doc
    print(json.dumps(result))


if __name__ == "__main__":
    main()
