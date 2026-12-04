"""Independently count the game records and extract each priced substitution."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from math import isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parents[1] / "arena"
ARMS = ("stock", "safety", "priced")


def inspect():
    raw = gzip.decompress((HERE / "games.jsonl.gz").read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    full = json.loads((HERE / "summary.json").read_bytes())
    slots = json.loads((ORIGINAL / "freeze.json").read_bytes())["stages"]["confirmation"]
    assert len(rows) == len(slots) == 384
    assert hashlib.sha256(raw).hexdigest() == full["journal_sha256"]
    selected, wins, eligible, identical = [], Counter(), 0, 0
    for slot, row in zip(slots, rows, strict=True):
        assert all(row[key] == value for key, value in slot.items())
        seat = row["seat"]
        for arm in ARMS:
            game = row[arm]
            assert len(game["points"]) == 4 and game["points"][game["winner"]] >= 10
            wins[arm] += int(game["winner"] == seat)
        quote = row["decisions"]["priced"]
        eligible += int(quote is not None)
        if quote is None or quote["selected"]["kind"] == "BUILD_SETTLEMENT":
            assert row["stock"] == row["priced"]
            identical += 1
            continue
        assert quote["selected"]["kind"] == "BUY_DEVELOPMENT_CARD"
        assert row["stock"]["trace"] != row["priced"]["trace"]
        price = quote["price"]
        assert price["buy_card"] and price["margin"] > 1 / 32
        assert isclose(price["margin"], price["card_value"] - price["settle_value"])
        draws, values = price["draw_probabilities"], price["card_type_values"]
        assert isclose(sum(draws.values()), 1) and isclose(
            sum(draws[face] * value for face, value in values.items()), price["card_value"]
        )
        best = max(values.values())
        selected.append(
            {
                "board": row["board"],
                "field": row["field"],
                "seat": seat,
                "turn": quote["turn"],
                "vertex": quote["stock"]["target"],
                "hand": quote["hand"],
                "own_points": quote["own_points"],
                "rival_public_points": quote["rival_visible_points"],
                "settle_vp": price["settle_value"],
                "card_first_vp": price["card_value"],
                "margin_vp": price["margin"],
                "missed_site_income": price["lost_site_income"],
                "port_vp": price["port_value"],
                "predicted_recovery_by_two": price["recovery_by_two"],
                "highest_conditional_card_values": {
                    face: {"value": value, "draw_probability": draws[face]}
                    for face, value in values.items()
                    if value == best
                },
                "safety_purchase": row["decisions"]["safety"]["selected"]["kind"],
                "actual_site": row["deferred_sites"]["priced"],
                "winners": {arm: row[arm]["winner"] for arm in ARMS},
                "final_focal_vp": {arm: row[arm]["points"][seat] for arm in ARMS},
                "priced_minus_stock_win": (
                    int(row["priced"]["winner"] == seat) - int(row["stock"]["winner"] == seat)
                ),
            }
        )
    assert dict(wins) == full["panels"]["all"]["wins"]
    assert eligible == full["panels"]["all"]["eligible"] and identical + len(selected) == len(rows)
    assert sum(p["priced_minus_stock_win"] for p in selected) == wins["priced"] - wins["stock"]
    return {
        "extension_boards": len(rows),
        "eligible": eligible,
        "identical_complete_priced_stock_records": identical,
        "wins": dict(wins),
        "positions": selected,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "verify"))
    mode = parser.parse_args().mode
    report = inspect()
    path = HERE / "positions.json"
    if mode == "write":
        path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    else:
        assert report == json.loads(path.read_bytes())
    print(f"Verified {report['extension_boards']} boards, {len(report['positions'])} substitutions")
