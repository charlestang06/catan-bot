"""Describe each observed purchase disagreement and independently recount its outcomes."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = ("stock", "priced", "army")


def quote_detail(record):
    pr, army = record["price"], record.get("army_price")
    return {
        "original_settle": pr["settle_value"],
        "original_card": pr["card_value"],
        "original_margin": pr["margin"],
        "army_settle": army["settle_value"],
        "army_card": army["card_value"],
        "army_margin": army["margin"],
        "knight_probability": army["knight_probability"],
        "original_knight_margin": army["original_knight_margin"],
        "new_knight_margin": army["four_turn_knight_margin"],
        "conditioned_on_drawing_knight": army["lines"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify"))
    args = parser.parse_args()
    raw = gzip.decompress((HERE / "games.jsonl.gz").read_bytes())
    summary = json.loads((HERE / "summary.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == summary["journal_sha256"]
    boards = list(map(json.loads, raw.splitlines()))
    assert len(boards) == 128 and len({r["board"] for r in boards}) == 128
    for field in ("all", "peers", "mixed"):
        rows = [r for r in boards if field in (r["field"], "all")]
        official = summary["panels"][field]
        assert {a: sum(r[a]["winner"] == r["seat"] for r in rows) for a in ARMS} == official["wins"]
        for lo, hi in (("army", "stock"), ("army", "priced"), ("priced", "stock")):
            sign = [
                int(r[lo]["winner"] == r["seat"]) - int(r[hi]["winner"] == r["seat"]) for r in rows
            ]
            check = official["paired"][lo + "_vs_" + hi]
            assert [r["board"] for r, d in zip(rows, sign, strict=True) if d == 1] == check[
                "gained"
            ]
            assert [r["board"] for r, d in zip(rows, sign, strict=True) if d == -1] == check["lost"]
    patterns, fractions = Counter(), Counter()
    changed = []
    for r in boards:
        rec = r["decisions"]["army"]
        if rec is None:
            continue
        key = rec.get("army_price")
        if key and key["evaluated"]:
            fractions["four_turn_race_evaluated"] += 1
        buy = [r[a]["trace"] != r["stock"]["trace"] for a in ("priced", "army")]
        patterns["/".join("card" if x else "settle" for x in buy)] += 1
        if not any(buy):
            continue
        seat = r["seat"]
        line = {
            "board": r["board"],
            "field": r["field"],
            "seat": seat,
            "turn": rec["turn"],
            "site": rec["stock"]["target"],
            "hand": rec["hand"],
            "own_vp": rec["own_points"],
            "rival_visible_points": rec["rival_visible_points"],
            "knights_at_choice": r["race"]["stock"]["knights_played_at_choice"],
            "army_holder_at_choice": r["race"]["stock"]["army_holder_at_choice"],
            "priced_buys": buy[0],
            "army_buys": buy[1],
            "quote": quote_detail(rec),
            "played": {},
        }
        for arm in ARMS:
            game, trace = r[arm], r["race"][arm]
            line["played"][arm] = {
                "winner": game["winner"],
                "focal_points": game["points"][seat],
                "end_turn": game["turn"],
                "card": trace["purchased_face"],
                "post_choice_army_transfers": [
                    e[1:] for e in game["army_transfers"] if e[0] >= rec["version"]
                ],
                "holds_army_at_end": trace["focal_holds_army_at_end"],
                "next_city": trace["focal_next_city"],
                "builds_exact_site": trace["first_build_of_target"],
                "site_fate": trace["site_fate"],
            }
        changed.append(line)
    data = {
        "source_sha256": summary["journal_sha256"],
        "eligible": sum(patterns.values()),
        **fractions,
        "priced_then_army_choices": dict(patterns),
        "all_card_cases": changed,
    }
    path = HERE / "decisions.json"
    if args.mode == "write":
        path.write_text(json.dumps(data, indent=2) + "\n")
    else:
        assert json.loads(path.read_bytes()) == data
    print("Verified", len(boards), "boards and", len(changed), "card positions", flush=True)


if __name__ == "__main__":
    main()
