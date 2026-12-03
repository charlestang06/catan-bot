"""Recompute paired win and point effects from public terminal journals."""

import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ARMS = ("base", "after_abstention", "after_refusal", "full_second")
CONTRASTS = [(a, "base") for a in ARMS[1:]] + [(a, "full_second") for a in ARMS[1:3]]
FIELDS = ("ordinary", "premium", "peer", "mixed")


def outcome(row, arm):
    game = row["arms"][arm]
    seat = row["seat"]
    return int(game["winner"] == seat), min(game["scores"][seat], 10)


def contrast(rows, focal, other):
    deltas, wins, losses = defaultdict(list), 0, 0
    for r in rows:
        win1, vp1 = outcome(r, focal)
        win0, vp0 = outcome(r, other)
        diff = win1 - win0
        wins += diff > 0
        losses += diff < 0
        deltas[(r.get("cohort"), r["field"])].append((diff, vp1 - vp0))
    rng = np.random.default_rng(941360)
    total = np.zeros((20000, 2))
    observed = np.zeros(2)
    for k in sorted(deltas):
        values = np.asarray(deltas[k])
        n = len(values)
        indices = rng.integers(0, n, (len(total), n))
        total += values[indices].sum(axis=1)
        observed += values.sum(axis=0)
    scale = np.array([100, 1]) / len(rows)
    (wmin, vmin), (wmax, vmax) = np.quantile(total * scale, [0.025, 0.975], axis=0)
    win, vp = observed * scale
    n = wins + losses
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(1 + min(wins, losses))) / 2**n)
    return {
        "gained": wins,
        "lost": losses,
        "win_pp": win,
        "win_95": [wmin, wmax],
        "exact_p": p,
        "capped_vp_delta": vp,
        "capped_vp_95": [vmin, vmax],
    }


def describe(rows, arm):
    totals, mechanism, sample = Counter(), defaultdict(Counter), {}
    for r in rows:
        seat, game = r["seat"], r["arms"][arm]
        base = r["arms"]["base"]
        totals["wins"] += game["winner"] == seat
        totals["capped_vp"] += min(10, game["scores"][seat])
        totals["changed_public_trajectories"] += base["trace"] != game["trace"]
        totals["changed_final_scores"] += base["scores"] != game["scores"]
        original = {}
        first_second = True
        for offer in game["offers"]:
            turn = offer["turn"]
            if offer["occasion"] == "first":
                original[turn] = offer
                trigger = "first"
            else:
                trigger = "after_abstention"
                if turn in original:
                    trigger = "after_acceptance" if original[turn]["accepted"] else "after_refusal"
                assert arm in (trigger, "full_second")
            z = mechanism[trigger]
            z["sent"] += 1
            z["payable"] += offer["payable"]
            z["accepted"] += offer["accepted"]
            if trigger == "after_refusal":
                first = original[turn]
                source = "payable" if first["payable"] else "unpayable"
                z[f"following_{source}_first_refusal"] += 1
                z[f"accepted_following_{source}_first_refusal"] += offer["accepted"]
                z["following_leader_premium_veto"] += first["premium_veto"]
            if offer["accepted"]:
                purchases = offer["focal_purchases"]
                first_purchase = purchases[0][0] if purchases else "no_paid_purchase"
                z[f"first_focal_purchase_{first_purchase}"] += 1
                z["point_build_same_turn"] += any(
                    kind in ("BUILD_SETTLEMENT", "BUILD_CITY") for kind, _ in purchases
                )
                z["recipient_had_next_turn"] += offer["recipient_had_turn"]
                partner_purchase = offer["recipient_first_purchase"]
                z["recipient_bought_next_turn"] += bool(partner_purchase)
                if partner_purchase:
                    z["recipient_first_purchase_was_point_build"] += partner_purchase[0] in (
                        "BUILD_SETTLEMENT",
                        "BUILD_CITY",
                    )
            if trigger != "first" and first_second:
                first_second = False
                if offer["accepted"] and game["winner"] == seat and base["winner"] != seat:
                    sample.setdefault(
                        "gain",
                        {
                            "board": r["board"],
                            "seat": seat,
                            "field": r["field"],
                            "turn": turn,
                            "trigger": trigger,
                            "offer": offer,
                            "base_scores": base["scores"],
                            "scores": game["scores"],
                        },
                    )
                if offer["accepted"] and game["winner"] != seat and base["winner"] == seat:
                    sample.setdefault(
                        "loss",
                        {
                            "board": r["board"],
                            "seat": seat,
                            "field": r["field"],
                            "turn": turn,
                            "trigger": trigger,
                            "offer": offer,
                            "base_scores": base["scores"],
                            "scores": game["scores"],
                        },
                    )
    return {"totals": totals, "offers": mechanism, "first_accepted_second_examples": sample}


def panel(rows, arms=ARMS):
    pairs = CONTRASTS if arms == ARMS else [("full_second", "base")]
    return {
        "boards": len(rows),
        "arms": {a: describe(rows, a) for a in arms},
        "effects": {f"{a}_vs_{b}": contrast(rows, a, b) for a, b in pairs},
    }


def published_rows():
    raw = gzip.decompress((HERE / "games.jsonl.gz").read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    freeze = json.loads((HERE / "freeze.json").read_bytes())
    assert [[r["board"], r["seat"], r["field"]] for r in rows] == freeze["boards"]
    assert len(rows) == len({r["board"] for r in rows}) == 256
    for row in rows:
        base = row["arms"]["base"]
        assert set(row["arms"]) == set(ARMS)
        for game in row["arms"].values():
            assert game["deck"] == base["deck"] and game["scores"][game["winner"]] >= 10
            assert all(x == y for x, y in zip(base["rolls"], game["rolls"]))
    return rows, hashlib.sha256(raw).hexdigest()


def main():
    rows, digest = published_rows()
    result = {
        "journal_sha256": digest,
        "pooled": panel(rows),
        "fields": {f: panel([r for r in rows if r["field"] == f]) for f in FIELDS},
    }
    (HERE / "summary.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
