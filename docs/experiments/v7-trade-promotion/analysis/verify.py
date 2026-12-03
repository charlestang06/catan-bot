"""Audit the registered assignments, terminal records and all three paired release tests."""

import argparse
import hashlib
import json
from collections import Counter

import numpy as np
from paired import ARMS, BOOTSTRAP_SEED, GAMES, HERE, PAIRS, PAYABLE, load, sha

PANELS = {
    "smoke": (199200900, 1),
    "development": (199201000, 16),
    "pilot": (199202000, 16),
    "confirmation": (199203000, 384),
}


def check_manifest(book):
    layouts = set()
    slots = set()
    for panel, (start, n) in PANELS.items():
        assigned = {int(b) for b, v in book["boards"].items() if v["panel"] == panel}
        assert assigned == set(range(start, start + n))
        for b in assigned:
            spec = book["boards"][str(b)]
            assert spec["layout"] not in layouts
            layouts.add(spec["layout"])
            assert {s["seat"] for s in spec["slots"]} == set(range(4)) and len(spec["slots"]) == 4
            roles = ["v7"] * 3 if b % 2 == 0 else ["v7", "ore_wheat_sheep", "port"]
            for s in spec["slots"]:
                seat = s["seat"]
                values = json.dumps(
                    [book["chance_namespace"], b, seat], separators=(",", ":")
                ).encode()
                chance = int(hashlib.sha256(values).hexdigest()[:16], 16)
                shift = (b + seat) % 3
                assert s["chance"] == chance and s["clockwise"] == roles[shift:] + roles[:shift]
                assert chance not in slots
                slots.add(chance)
    assert len(layouts) == 417 and len(slots) == 417 * 4


def check_run(run, seat, name):
    assert run["won"] == (run["winner"] == seat) and run["winner"] in range(4)
    assert run["winner_points"] >= run["goal"] and run["goal"] > 0 and run["turns"] > 0
    assert len(run["trace"]) == 64 and int(run["trace"], 16) >= 0
    assert len(run["setup"]) == 16
    assert len(run["opening_targets"]) == 2
    assert run["first_target"] == run["opening_targets"][0][0]
    tracker = run["first_target"]
    settlements = [t for t, k, p in run["paid_builds"] if k == "BUILD_SETTLEMENT" and p == tracker]
    assert run["first_target_turn"] == (min(settlements) if settlements else None)
    assert all(k in PAYABLE and 0 <= t <= run["turns"] for t, k, p in run["paid_builds"])
    assert len({w["turn"] for w in run["windows"]}) == len(run["windows"])
    assert run["rolls"] and all(2 <= dice <= 12 for turn, dice in run["rolls"])
    for w in run["windows"]:
        assert 0 <= w["turn"] <= run["turns"] and np.isfinite(w["ms"]) and w["ms"] >= 0
        assert len(w["prefix"]) == 64
        if w["protected"]:
            assert w["sent"] == w["protected"]
        if name == "default":
            assert w["sent"] == w["protected"]
        if not w["sent"]:
            assert not w.get("accepted") and not w.get("first_paid")
            continue
        p, give, take = w["sent"]
        assert p in range(4) and p != seat and type(w["accepted"]) is bool
        assert len(give) == len(take) == 5 and sum(give) > 0 and sum(take) > 0
        assert all(type(v) is int and v >= 0 for v in give + take)
        assert all(not (x and y) for x, y in zip(give, take))
        assert w["fallback"] == (w["sent"] if w["protected"] is None else None)
        assert all(x >= y for x, y in zip(w["hand"], give, strict=True))
        if w["accepted"]:
            same_turn = [(k, p) for t, k, p in run["paid_builds"] if t == w["turn"]]
            # The proposal window is the first post-roll opportunity for that actor.
            if same_turn:
                assert (w["first_paid"], w.get("first_paid_target")) == same_turn[0]
            else:
                assert not w.get("first_paid")
        else:
            assert not w.get("first_paid")


def ci_from_joint(matrix):
    # Reconstruct the bootstrap from counts of discordant wins on each board.
    # Each board has four assignments. Work in numbers of wins until the division.
    block = (matrix[:, :, 0] - matrix[:, :, 1]).sum(axis=1).astype(int)
    n = len(block)
    if n < 2:
        return None
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    total = []
    for _ in range(40):
        picks = rng.choice(n, size=(500, n), replace=True)
        total.extend(block[picks].sum(axis=1))
    bounds = np.percentile(total, [100 * 0.05 / 6, 2.5, 97.5, 100 * (1 - 0.05 / 6)]) / (4 * n)
    return {"ci95": bounds[1:3].tolist(), "bonferroni_ci": [bounds[0], bounds[3]]}


def contrast_ok(summary, name, margin):
    c = summary["comparisons"][name]
    return c["delta"] >= margin and c["whole_board"]["bonferroni_ci"][0] > 0


def qualifies(summary, name):
    metric = f"{name}_minus_default"
    c = summary["comparisons"][metric]
    return bool(
        contrast_ok(summary, metric, 0.04) and all(k["delta"] > 0 for k in c["by_lineup"].values())
    )


def verify(panel):
    manifest = GAMES / "boards.json"
    book = json.loads(manifest.read_bytes())
    check_manifest(book)
    rows = load(panel)
    prefix, n = PANELS[panel]
    expected = {(b, s) for b in range(prefix, prefix + n) for s in range(4)}
    keyed = {(r["board"], r["seat"]): r for r in rows}
    assert keyed.keys() == expected and len(rows) == len(expected)
    lock_sets = {k: set() for k in ARMS}
    for r in rows:
        entry = book["boards"][str(r["board"])]
        assert entry["panel"] == panel and entry["layout"] == r["layout"]
        slot = next(s for s in entry["slots"] if s["seat"] == r["seat"])
        assert slot["chance"] == r["chance"] and slot["clockwise"] == r["clockwise"]
        assert set(r["arms"]) == set(ARMS) and set(r["locks"]) == set(ARMS)
        for name in ARMS:
            lock_sets[name].add(r["locks"][name])
            check_run(r["arms"][name], r["seat"], name)
    root = HERE.parents[3]
    for a, v in lock_sets.items():
        lock_path = GAMES / ("candidate-lock.json" if a == "candidate" else "controls-lock.json")
        assert v == {sha(lock_path)}
        for name, digest in json.loads(lock_path.read_bytes()).items():
            assert sha(root / name) == digest
    native = root / "runs/v7-trade-promotion/native/src"
    assert book["native"]["commit"] == "a691c401256c738205284ade398be7f0abc2c775"
    for file, digest in book["native"]["files"].items():
        assert sha(native / file) == digest
    summary = json.loads((HERE / f"{panel}.json").read_bytes())
    assert summary["boards"] == n and summary["games_per_arm"] == len(rows)
    assert summary["cases_sha256"] == sha(GAMES / panel / "cases.jsonl.gz")
    recovered = {}
    for left, right in PAIRS:
        key = left + "_minus_" + right
        c = summary["comparisons"][key]
        matr = np.array(
            [
                [[int(keyed[b, s]["arms"][a]["won"]) for a in (left, right)] for s in range(4)]
                for b in range(prefix, prefix + n)
            ]
        )
        totals = matr.sum(axis=(0, 1))
        joint = Counter(map(tuple, matr.reshape(-1, 2)))
        assert c["wins"] == totals.tolist()
        assert (
            c["joint"]["left_only"],
            c["joint"]["right_only"],
            c["joint"]["both"],
            c["joint"]["neither"],
        ) == (joint[1, 0], joint[0, 1], joint[1, 1], joint[0, 0])
        delta = float((totals[0] - totals[1]) / (4 * n))
        assert np.isclose(c["delta"], delta, rtol=0, atol=1e-14)
        ci = ci_from_joint(matr)
        if ci is None:
            assert c["whole_board"] is None
        else:
            for level, value in ci.items():
                assert np.allclose(c["whole_board"][level], value, rtol=0, atol=1e-14)
        recovered[key] = {
            "wins": totals.tolist(),
            "discordant": [joint[1, 0], joint[0, 1]],
            "win_rate_difference": delta,
            "whole_board": ci,
        }
    result = {
        "panel": panel,
        "boards": n,
        "games_per_arm": len(rows),
        "terminal_games": len(rows) * len(ARMS),
        "physical_layouts": 417,
        "board_manifest_sha256": sha(manifest),
        "raw_cases_sha256": summary["cases_sha256"],
        "source_locks": {k: next(iter(v)) for k, v in lock_sets.items()},
        "recovered": recovered,
    }
    if panel == "confirmation":
        l_ok = qualifies(summary, "learned")
        c_ok = qualifies(summary, "candidate") and contrast_ok(
            summary, "candidate_minus_learned", 0.02
        )
        result["statistical_promotion_rule"] = {
            "learned": l_ok,
            "candidate": c_ok,
            "selection": "candidate" if c_ok else "learned" if l_ok else "default",
        }
    (HERE / f"{panel}-verification.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(panel, result["terminal_games"], "terminal games verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=PANELS)
    verify(parser.parse_args().panel)
