"""Independent, lightweight journal check and root-level outcome attribution."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def horizon(root):
    # The focal player's next ordinary turn begins after these intervening turns.
    distance = (root["actor"] - root["turn_owner"]) % 4 or 4
    return root["turn"] + distance


def inspect(rows, arm):
    counts = Counter()
    cases = []
    for r in rows:
        b, a, s = r["stock"], r["arms"][arm], r["seat"]
        root = a["root"]
        if not root:
            assert a["trace"] == b["trace"] and a["winner"] == b["winner"]
            continue
        assert a["trace"] != b["trace"] and a["deck"] == b["deck"]
        assert root["stock"]["decision"] != root["selected"]["decision"]
        counts["decisions"] += 1
        counts[root["origin"]] += 1
        for key in ("stock", "selected", "defensive", "own_race"):
            w = root[key]["winner_share"]
            assert len(w) == 4 and 0 <= sum(w) < 1.000001
        assert root["own_race"]["winner_share"][s] >= root["selected"]["winner_share"][s]
        stock_shares, new_shares = (root[key]["winner_share"] for key in ("stock", "selected"))
        counts[root["origin"] + "_same_modeled_winner_shares"] += stock_shares == new_shares
        counts[root["origin"] + "_both_zero_modeled_wins"] += not any(stock_shares + new_shares)
        counts[root["origin"] + "_own_or_defense_share_improved"] += (
            new_shares[s] > stock_shares[s]
            or sum(new_shares) - new_shares[s] < sum(stock_shares) - stock_shares[s] - 1e-7
        )
        if arm == "robber":
            counts["changed_hex"] += (
                root["stock"]["decision"]["target"] != root["selected"]["decision"]["target"]
            )
            counts["changed_victim"] += (
                root["stock"]["decision"]["partner"] != root["selected"]["decision"]["partner"]
            )
        last = horizon(root)
        bw, aw = b["winner"] == s, a["winner"] == s
        if bw != aw:
            counts["focal_win_flips"] += 1
        if b["winner"] != a["winner"]:
            counts["any_winner_flips"] += 1
        losses = []
        for label, row in (("stock", b), ("selected", a)):
            before = row["winner"] != s and row["turn"] < last
            counts[label + "_rival_won_before_next"] += before
            losses.append(before)
        counts["bought_next_turn"] += losses == [True, False]
        counts["gave_up_next_turn"] += losses == [False, True]
        predicted = [
            round(root["selected"]["winner_share"][i] - root["stock"]["winner_share"][i], 3)
            for i in range(4)
        ]
        cases.append(
            {
                "board": r["board"],
                "field": r["field"],
                "seat": s,
                "turn": root["turn"],
                "origin": root["origin"],
                "stock": root["stock"]["decision"],
                "selected": root["selected"]["decision"],
                "projected_win_change_by_seat": predicted,
                "outcomes": [[b["winner"], b["turn"]], [a["winner"], a["turn"]]],
                "responses": [a.get("stock_response"), a.get("alternate_response")],
            }
        )
    return {"counts": counts, "cases": cases}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    args = p.parse_args()
    raw = gzip.decompress((HERE / (args.stage + "-games.jsonl.gz")).read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    report = json.loads((HERE / (args.stage + "-summary.json")).read_text())
    assert hashlib.sha256(raw).hexdigest() == report["journal_sha256"]
    assert len({r["layout"] for r in rows}) == len(rows)
    assert set(Counter((r["seat"], r["field"]) for r in rows).values()) == {len(rows) // 8}
    result = {}
    for arm in rows[0]["arms"]:
        item = inspect(rows, arm)
        assert item["counts"]["decisions"] == report["panels"][arm]["all"]["counts"].get(
            "changed", 0
        )
        result[arm] = item
        print(arm, dict(item["counts"]))
    (HERE / (args.stage + "-cases.json")).write_text(json.dumps(result, indent=2) + "\n")
