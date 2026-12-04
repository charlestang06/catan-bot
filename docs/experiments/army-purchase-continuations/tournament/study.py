"""Recount subsequent public purchases and winners after recorded Army claims."""

import argparse
import gzip
import hashlib
import json
import runpy
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "largest-army-race/tournament"
RACE = runpy.run_path(str(PRIOR / "study.py"))


def events_after(game, before):
    events = game["events"]
    first = RACE["AUDIT"]["SETUP_BOUNDARY"](events)
    turn = 1
    purchases = []
    homes = Counter(dict.fromkeys(RACE["AUDIT"]["SEATS"], 2))
    holders, scores = {}, {}
    road_uncertain = False
    for i in range(first, len(events)):
        e = events[i]
        if e[0] in ("build", "buy_dev"):
            purchases.append((i, turn, e[1], e[2] if e[0] == "build" else "dev_card"))
        if e[0] == "build" and e[2] in ("city", "settlement"):
            homes[e[1]] += 1
            if e[2] == "settlement" and holders.get("longest_road") not in (None, e[1]):
                road_uncertain = True
        elif e[0] in RACE["AUDIT"]["AWARDS"]:
            holders[e[0]] = e[1]
            if e[0] == "longest_road":
                road_uncertain = False
            else:
                scores[i] = (
                    RACE["AUDIT"]["public_scores"](homes, holders),
                    holders.get("longest_road") if road_uncertain else None,
                )
        turn += int(e[0] == "end")
    assert turn == before["regular_turns"]
    for a in before["awards"]:
        i, seat, start, prev = (a[k] for k in ("event", "seat", "turn", "previous"))
        assert events[i] == ["largest_army", seat]
        assert seat == 1 + (start - 1) % 4
        buys = [p for p in purchases if p[0] > i and p[2] == seat]
        buildings = [p for p in buys if p[3] in ("city", "settlement")]
        winner = game["winner"]
        final_buys = [list(p) for p in purchases if p[1] == turn and p[2] == winner]
        yield {
            "game": game["id"],
            **a,
            "winner": winner,
            "winning_role": "recipient"
            if winner == seat
            else "former_holder"
            if winner == prev
            else "other",
            "end_turn": turn,
            "visible_after_by_seat": list(scores[i][0]),
            "potentially_neutral_road_holder": scores[i][1],
            "winner_terminal_turn_purchases": final_buys,
            "first_purchase": list(buys[0]) if buys else None,
            "first_scoring_building": list(buildings[0]) if buildings else None,
            "through_two": [list(p) for p in buys if p[1] <= start + 8],
        }


def count(rows):
    first, buildings, roles = Counter(), Counter(), Counter()
    for r in rows:
        roles[r["winning_role"]] += 1
        buys = r["through_two"]
        first[buys[0][3] if buys else "none"] += 1
        b = next((x[3] for x in buys if x[3] in ("city", "settlement")), "none")
        buildings[b] += 1
    return {
        "claims": len(rows),
        "distinct_games": len({r["game"] for r in rows}),
        "winning_role": dict(roles),
        "first_purchase_through_two": dict(first),
        "first_scoring_building_through_two": dict(buildings),
        "table_ended_on_claim_turn": sum(r["turn"] == r["end_turn"] for r in rows),
        "three_recipient_turns_available": sum(r["end_turn"] >= r["turn"] + 8 for r in rows),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("write", "verify"))
    args = p.parse_args()
    archive = RACE["AUDIT"]["SOURCE"].read_bytes()
    _, *games = map(json.loads, gzip.decompress(archive).splitlines())
    prior = {
        r["game"]: r
        for r in map(
            json.loads, gzip.decompress((PRIOR / "games.jsonl.gz").read_bytes()).splitlines()
        )
    }
    assert {g["id"] for g in games} == set(prior) and len(games) == 105
    rows = [r for g in games for r in events_after(g, prior[g["id"]])]
    entries = b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in rows)
    groups = {
        "all": rows,
        "first": [r for r in rows if r["previous"] is None],
        "transfers": [r for r in rows if r["previous"] is not None],
    }
    transfers = groups["transfers"]
    groups["transfers_before_terminal_turn"] = [r for r in transfers if r["turn"] < r["end_turn"]]
    groups["transfers_with_three_recipient_turns_available"] = [
        r for r in transfers if r["turn"] + 8 <= r["end_turn"]
    ]
    out = {
        "games": len(games),
        "source_sha256": hashlib.sha256(archive).hexdigest(),
        "claims_sha256": hashlib.sha256(entries).hexdigest(),
        **{k: count(v) for k, v in groups.items()},
    }
    a, b = HERE / "claims.jsonl.gz", HERE / "summary.json"
    if args.phase == "write":
        a.write_bytes(gzip.compress(entries, mtime=0))
        b.write_text(json.dumps(out, indent=2) + "\n")
    else:
        assert gzip.decompress(a.read_bytes()) == entries and json.loads(b.read_bytes()) == out
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
