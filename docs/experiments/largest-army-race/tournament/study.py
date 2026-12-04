"""Recount public Knight races, cities and finishes in 105 championship games."""

import argparse
import gzip
import hashlib
import json
import runpy
from collections import Counter
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
AUDIT = runpy.run_path(str(HERE.parents[1] / "v8-mid-late-priorities/championship/audit.py"))
BRICK = "-NplKRxD_JeajiKo7I-h"


def trace(game):
    events = game["events"]
    checked = AUDIT["trace"](game)[0]
    start = AUDIT["SETUP_BOUNDARY"](events)
    winner = game["winner"]
    turn = 1
    knights, held = Counter(), Counter()
    seconds, awards, cities = [], [], []
    holder = None
    brick_events = []
    for i in range(start, len(events)):
        e = events[i]
        kind = e[0]
        if kind == "bank_shortage":
            continue
        seat = e[1]
        if kind in ("build", "roll", "end", "buy_dev", "play_dev", "largest_army"):
            assert seat == (turn - 1) % 4 + 1
        if kind == "play_dev":
            held[seat] -= 1
            assert held[seat] >= 0
            if e[2] == "knight":
                knights[seat] += 1
                rival_count = max(knights[s] for s in AUDIT["SEATS"] if s != seat)
                earns = seat != holder and knights[seat] >= 3 and knights[seat] > rival_count
                assert earns == (events[i + 1 : i + 2] == [["largest_army", seat]])
                if knights[seat] == 2:
                    seconds.append(
                        {
                            "seat": seat,
                            "turn": turn,
                            "event": i,
                            "rival_knights": rival_count,
                            "incumbent": holder,
                            "other_cards_held": held[seat],
                        }
                    )
        elif kind == "buy_dev":
            held[seat] += 1
        elif kind == "largest_army":
            awards.append(
                {
                    "seat": seat,
                    "turn": turn,
                    "event": i,
                    "previous": holder,
                    "knights": knights[seat],
                }
            )
            holder = seat
        elif kind == "build" and e[2] == "city":
            cities.append({"seat": seat, "turn": turn, "event": i})
        if game["id"] == BRICK and (
            kind == "largest_army"
            or kind == "play_dev"
            and e[2] == "knight"
            or kind == "build"
            and e[2] == "city"
        ):
            brick_events.append({"turn": turn, "event": i, "action": e})
        if kind == "end":
            turn += 1
    assert [(a["event"], a["seat"], a["previous"]) for a in awards] == [
        (a["event"], a["to"], a["from"]) for a in checked["awards"] if a["kind"] == "largest_army"
    ]
    for s in seconds:
        seat, event = s["seat"], s["event"]
        own_award = next((a for a in awards if a["seat"] == seat and a["event"] > event), None)
        city = next((c for c in cities if c["seat"] == seat and c["event"] > event), None)
        for label, record in (("claim_in_own_turns", own_award), ("city_in_own_turns", city)):
            if record:
                assert (record["turn"] - s["turn"]) % 4 == 0
            s[label] = (record["turn"] - s["turn"]) // 4 if record else None
        s["city_before_claim"] = bool(
            city and (not own_award or city["event"] < own_award["event"])
        )
        s["held_at_end"] = holder == seat
        s["won"] = winner == seat
    return {
        "game": game["id"],
        "winner": winner,
        "regular_turns": turn,
        "final_scores": game["scoresBySeat"],
        "seconds": seconds,
        "awards": awards,
        "cities": cities,
        "brick_events": brick_events,
    }


def count_seconds(rows):
    out = {}
    for name, pool in {
        "all": rows,
        "no_rival_at_two": [s for s in rows if s["rival_knights"] < 2],
        "rival_already_at_two_or_more": [s for s in rows if s["rival_knights"] >= 2],
        "another_player_already_holds_army": [s for s in rows if s["incumbent"] is not None],
    }.items():
        claims = [s["claim_in_own_turns"] for s in pool if s["claim_in_own_turns"] is not None]
        cities = [s["city_in_own_turns"] for s in pool if s["city_in_own_turns"] is not None]
        out[name] = {
            "seats": len(pool),
            "claimed_army": len(claims),
            "claimed_within_four": sum(k <= 4 for k in claims),
            "median_own_turns_to_claim_if_claimed": median(claims) if claims else None,
            "held_at_end": sum(s["held_at_end"] for s in pool),
            "won": sum(s["won"] for s in pool),
            "city_within_four": sum(k <= 4 for k in cities),
            "city_after_second_knight": len(cities),
            "city_before_any_later_claim": sum(s["city_before_claim"] for s in pool),
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("collect", "verify"))
    phase = parser.parse_args().phase
    data = AUDIT["SOURCE"].read_bytes()
    catalog, *games = map(json.loads, gzip.decompress(data).splitlines())
    rows = [trace(g) for g in games]
    assert len(rows) == len({g["game"] for g in rows}) == len(catalog["games"]) == 105
    awarded = [g for g in rows if g["awards"]]
    first_wins = [g for g in awarded if g["awards"][0]["seat"] == g["winner"]]
    last_wins = [g for g in awarded if g["awards"][-1]["seat"] == g["winner"]]
    result = {
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "games": len(rows),
        "games_with_army": len(awarded),
        "total_claims": sum(len(g["awards"]) for g in rows),
        "games_with_transfer": sum(len(g["awards"]) > 1 for g in rows),
        "first_holder_won": len(first_wins),
        "terminal_holder_won": len(last_wins),
        "army_on_winning_turn": sum(g["awards"][-1]["turn"] == g["regular_turns"] for g in awarded),
        "first_holder_retained_and_lost": sum(
            len(g["awards"]) == 1 and g["winner"] != g["awards"][0]["seat"] for g in awarded
        ),
        "after_second_knight": count_seconds([s for g in rows for s in g["seconds"]]),
    }
    raw = b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in rows)
    result["rows_sha256"] = hashlib.sha256(raw).hexdigest()
    journal, summary = HERE / "games.jsonl.gz", HERE / "summary.json"
    if phase == "collect":
        journal.write_bytes(gzip.compress(raw, mtime=0))
        summary.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert gzip.decompress(journal.read_bytes()) == raw
        assert json.loads(summary.read_bytes()) == result
    print(json.dumps(result))
    print(json.dumps(next(r for r in rows if r["game"] == BRICK)))


if __name__ == "__main__":
    main()
