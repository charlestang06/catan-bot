"""Compare two frozen journals without replaying additional games."""

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
LOCK = "0419522b8c19f33ea23ae31e3c13971e252c6cc5515d8b0321f49757b0b2d8ea"


def read(path):
    raw = gzip.decompress(path.read_bytes())
    return list(map(json.loads, raw.splitlines())), hashlib.sha256(raw).hexdigest()


def terminal_turn(first_roll, game):
    # Catan awards a terminal victory on a player's own turn. If the last
    # roller was someone else, the next player ended the game before rolling.
    turn = game["rolls"][-1][0]
    first_turn, first_actor = first_roll
    actor = (first_actor + turn - first_turn) % 4
    if game["winner"] == actor:
        return turn
    assert game["winner"] == (actor + 1) % 4
    return turn + 1


def sign_test(gains, losses):
    n = gains + losses
    if not n:
        return 1.0
    lower = sum(math.comb(n, j) for j in range(min(gains, losses) + 1))
    return min(1.0, 2 * lower / 2**n)


def field_summary(pairs):
    gains = losses = v7_wins = v8_wins = changed_winners = 0
    rng = np.random.default_rng(986754733)
    strata = {}
    timing = Counter()
    offer_counts = {v: Counter() for v in ("v7", "v8")}
    for r, v8, turn in pairs:
        v7 = r["v7"]
        old_won = v7["winner"] == r["seat"]
        new_won = v8["winner"] == r["seat"]
        v7_wins += old_won
        v8_wins += new_won
        gains += new_won and not old_won
        losses += old_won and not new_won
        changed_winners += v7["winner"] != v8["winner"]
        strata.setdefault((r["field"], r["seat"]), []).append(int(new_won) - int(old_won))
        for v, arm in (("v7", v7), ("v8", v8)):
            offer_counts[v].update({k: arm[k] for k in ("sent", "accepted", "windows")})
        if v7["trace"] == v8["trace"]:
            timing["identical_trace"] += 1
        elif v7["winner"] != v8["winner"]:
            timing["different_winner"] += 1
        else:
            relation = "earlier" if turn < r["terminal"]["turn"] else "later" if turn > r["terminal"]["turn"] else "same_turn"
            timing["same_winner_" + relation] += 1
    n = len(pairs)
    estimates = np.zeros(20000)
    for _, group in sorted(strata.items()):
        estimates += rng.choice(np.asarray(group), (len(estimates), len(group))).sum(axis=1)
    return {
        "boards": n, "v7_wins": v7_wins, "v8_wins": v8_wins,
        "delta_pp": 100 * (gains - losses) / n, "gained": gains, "lost": losses,
        "paired_ci95_pp": (100 * np.quantile(estimates / n, [.025, .975])).tolist(),
        "exact_sign_test_p": sign_test(gains, losses),
        "any_winner_change": changed_winners, "changed_trace": n - timing["identical_trace"],
        "trace_and_timing": dict(timing), "offers": {v: dict(c) for v, c in offer_counts.items()},
        **({"focal_outcome_change_upper95_pp": 100 * (1 - .05 ** (1 / n))} if gains + losses == 0 else {}),
    }


def menu_summary(pairs, kind):
    menus = [(r, m) for r, _, _ in pairs for m in r["opportunities"] if m["menu"] == kind]
    proofs = [(r, m) for r, m in menus if m["winning_route"]]
    differing = [(r, m) for r, m in proofs if m["v7"] != m["winning_route"][0]]
    return {
        "menus": len(menus), "boards": len({r["board"] for r, _ in menus}),
        "board_turns": len({(r["board"], m["turn"]) for r, m in menus}),
        "by_known_score": dict(sorted(Counter(m["vp"] for _, m in menus).items())),
        "proof_menus": len(proofs), "proof_boards": len({r["board"] for r, _ in proofs}),
        "different_v7_action_menus": len(differing),
        "different_v7_action_boards": len({r["board"] for r, _ in differing}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pricing", type=Path, default=HERE.parent)
    args = parser.parse_args()
    raw_lock = (args.pricing / "freeze.json").read_bytes()
    assert hashlib.sha256(raw_lock).hexdigest() == LOCK
    schedule = json.loads(raw_lock)["schedule"]
    v7s, v7_sha = read(HERE / "v7-games.jsonl.gz")
    v8s, v8_sha = read(args.pricing / "games.jsonl.gz")
    assert len(schedule) == 256
    pairs, changed = [], []
    for actual, competitor, assigned in zip(v7s, v8s, schedule, strict=True):
        assert all(actual[k] == competitor[k] == assigned[k] for k in ("board", "seat", "field"))
        old, new = actual["v7"], competitor["protected"]
        assert old["deck"] == new["deck"]
        assert all(x == y for x, y in zip(old["rolls"], new["rolls"]))
        for arm in (old, new):
            winner = arm["winner"]
            assert 0 <= winner < 4 and arm["points"][winner] >= 10 and len(arm["points"]) == 4
            assert arm["fallback_accepted"] == 0 and len(arm["trace"]) == 64
        assert terminal_turn(actual["first_roll"], old) == actual["terminal"]["turn"]
        turn8 = terminal_turn(actual["first_roll"], new)
        pairs.append((actual, new, turn8))
        if old["trace"] == new["trace"]:
            assert old == new
        else:
            changed.append({
                "board": actual["board"], "field": actual["field"], "seat": actual["seat"],
                "v7_winner": old["winner"], "v8_winner": new["winner"],
                "v7_terminal_turn": actual["terminal"]["turn"], "v8_terminal_turn": turn8,
                "v7_roll_count": len(old["rolls"]), "v8_roll_count": len(new["rolls"]),
                "v7_points": old["points"], "v8_points": new["points"],
                "v7_proven_road_building_menus": [m for m in actual["opportunities"] if m["winning_route"]],
            })
    result = {
        "parent_freeze_sha256": LOCK, "v7_journal_sha256": v7_sha, "parent_two_arm_journal_sha256": v8_sha,
        "fields": {f: field_summary([p for p in pairs if f in ("all", p[0]["field"])]) for f in ("all", "peer", "mixed")},
        "v7_road_building": {k: menu_summary(pairs, k) for k in ("card", "continuation")},
        "changed_boards": changed,
    }
    (HERE / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["fields"]["all"]), flush=True)
    print(json.dumps(result["v7_road_building"]), flush=True)


if __name__ == "__main__":
    main()
