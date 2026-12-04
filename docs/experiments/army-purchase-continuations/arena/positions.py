"""Extract all evaluated race positions and independently check signed winner changes."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = ("stock", "priced", "army", "continuation")


def prices(row):
    quote = row["decisions"]["continuation"]
    return {
        "stock_settlement": quote["stock"]["target"],
        "released_margin": quote["price"]["margin"],
        "army_margin": quote["army_price"]["margin"],
        "continuation_margin": quote["continuation_price"]["margin"],
        "public_continuation": quote["continuation_price"],
    }


def extract():
    raw = gzip.decompress((HERE / "games.jsonl.gz").read_bytes())
    summary = json.loads((HERE / "summary.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == summary["journal_sha256"]
    boards = list(map(json.loads, raw.splitlines()))
    for field, their in summary["panels"].items():
        rows = [r for r in boards if field in ("all", r["field"])]
        assert len(rows) == their["boards"]
        counts = {arm: sum(r[arm]["winner"] == r["seat"] for r in rows) for arm in ARMS}
        assert counts == their["wins"]
        for arm in ARMS[:-1]:
            changes = [
                int(r["continuation"]["winner"] == r["seat"]) - int(r[arm]["winner"] == r["seat"])
                for r in rows
            ]
            official = their["paired"]["continuation_vs_" + arm]
            for label, d in (("gained", 1), ("lost", -1)):
                assert [
                    r["board"] for r, x in zip(rows, changes, strict=True) if x == d
                ] == official[label]
    cases = []
    choices = Counter()
    reasons = Counter()
    evaluated = 0
    for r in boards:
        d = r["decisions"]["continuation"]
        if not d:
            continue
        buy = {k: r[k]["trace"] != r["stock"]["trace"] for k in ARMS}
        assert all(
            buy[k] == (v["selected"]["kind"] == "BUY_DEVELOPMENT_CARD")
            for k, v in r["decisions"].items()
        )
        choices["/".join("card" if buy[k] else "settle" for k in ARMS[1:])] += 1
        active = d.get("continuation_price")
        reasons[active["reason"] if active else "no_original_price"] += 1
        if active and active["evaluated"]:
            evaluated += 1
        if not (any(buy.values()) or (active and active["evaluated"])):
            continue
        s = r["seat"]
        actions = {}
        for arm in ARMS:
            game, info = r[arm], r["purchases_after"][arm]
            actions[arm] = {
                "buys": buy[arm],
                "winner": game["winner"],
                "focal_points": game["points"][s],
                "end_turn": game["turn"],
                "card": info["purchased_face"],
                "post_choice_army_transfers": [
                    a[1:] for a in game["army_transfers"] if a[0] >= d["version"]
                ],
                "holds_army_at_finish": info["focal_holds_army_at_end"],
                "next_city": info["focal_next_city"],
                "settlement_fate": info["site_fate"],
                "acquired_target_turn": info["first_build_of_target"],
            }
        cases.append(
            {
                "board": r["board"],
                "field": r["field"],
                "seat": s,
                "turn": d["turn"],
                "target": d["stock"]["target"],
                "own_vp": d["own_points"],
                "rival_visible_points": d["rival_visible_points"],
                "hand": d["hand"],
                "public_knights": r["purchases_after"]["stock"]["knights_played_at_choice"],
                "initial_holder": r["purchases_after"]["stock"]["army_holder_at_choice"],
                "prices": prices(r),
                "outcomes": actions,
            }
        )
    return {
        "journal_sha256": summary["journal_sha256"],
        "boards": len(boards),
        "eligible": sum(choices.values()),
        "evaluated": evaluated,
        "forecast_reasons": dict(reasons),
        "priced_army_continuation_choices": dict(choices),
        "cases": cases,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("write", "verify"))
    mode = p.parse_args().mode
    result = extract()
    path = HERE / "decisions.json"
    if mode == "write":
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    else:
        assert json.loads(path.read_bytes()) == result
    print(
        result["eligible"],
        "eligible;",
        result["evaluated"],
        "evaluated;",
        len(result["cases"]),
        "recorded game positions",
    )
