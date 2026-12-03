"""Independently validate paired recipient-selection outcomes and both registered intervals."""

import argparse
import gzip
import json
import sys
from collections import Counter

import numpy as np
from run import DATA, HERE, STUDY, digest, expected_arms, game, lock, reference, screen, seats

sys.path.insert(0, str(STUDY / "analysis"))
from paired import compare_changes, first_difference, offer_statistics
from verify import check_run

SEED = 199207979


def paired(rows, left, right, adoption=False):
    indexes = sorted({r["board"] for r in rows})
    joint = Counter()
    blocks = {b: [] for b in indexes}
    for row in rows:
        a, b = (int(row["arms"][name]["winner"] == row["seat"]) for name in (left, right))
        joint[a, b] += 1
        blocks[row["board"]].append(a - b)
    sizes = {len(v) for v in blocks.values()}
    assert sizes in ({4}, {1})
    values = np.array([sum(v) / len(v) for v in blocks.values()])
    boot = np.random.default_rng(SEED).choice(values, (20000, len(values)), replace=True).mean(1)
    lower, low, high, upper = np.quantile(boot, [0.0125, 0.025, 0.975, 0.9875])
    return {
        "boards": len(values),
        "games_per_arm": len(rows),
        "wins": [joint[1, 1] + joint[1, 0], joint[1, 1] + joint[0, 1]],
        "left_only": joint[1, 0],
        "right_only": joint[0, 1],
        "both": joint[1, 1],
        "neither": joint[0, 0],
        "delta": float(values.mean()),
        "ci95": [float(low), float(high)],
        "simultaneous": None if adoption else [float(lower), float(upper)],
    }


def first_recipients(rows, reference_arm):
    """Compare genuine replies when the two arms diverge solely on the recipient."""
    counts = Counter()
    for row in rows:
        different = first_difference(row, "partner", reference_arm)
        if different is None:
            counts["identical_trajectories"] += 1
            continue
        d, r = different
        if not d["sent"] or not r["sent"] or d["sent"][1:] != r["sent"][1:]:
            counts["first_difference_includes_different_price_or_pass"] += 1
            continue
        assert d["sent"][0] != r["sent"][0]
        counts["identical_price_different_recipient"] += 1
        da, ra = d["accepted"], r["accepted"]
        group = (
            "both" if da and ra else "partner_only" if da else "reference_only" if ra else "neither"
        )
        counts["accepted_" + group] += 1
        for name, window in (("partner", d), ("reference", r)):
            counts[name + "_led_to_same_turn_paid_build"] += bool(window.get("first_paid"))
    return dict(counts)


def verify_records(panel, rows):
    which = expected_arms(panel)
    expected = {(b, s["seat"]): s for b, s in seats(panel)}
    assert len(expected) == len(rows) == len({(r["board"], r["seat"]) for r in rows})
    for row in rows:
        board, seat = row["board"], row["seat"]
        slot = expected[board, seat]
        assert row["layout"] == DATA[str(board)]["layout"]
        assert row["chance"] == slot["chance"] and row["clockwise"] == slot["clockwise"]
        assert set(row["arms"]) == set(which)
        for name in which:
            assert row["locks"][name] == lock(name)
            run = row["arms"][name]
            check_run(run, seat, name)
            if name != "partner":
                continue
            for w in run["windows"]:
                base = w["learned_original"]
                if w["sent"] is not None:
                    assert base is not None and base[1:] == w["sent"][1:]
                else:
                    assert base is None
                if not w["fallback"]:
                    assert base == w["sent"]


def summarize(panel):
    path = HERE / panel / "cases.jsonl.gz"
    with gzip.open(path, "rt") as f:
        rows = sorted(map(json.loads, f), key=lambda r: (r["board"], r["seat"]))
    screen()
    # Publication verified predecessor worker checkpoints. An independent audit
    # can read the committed predecessor summaries and archives on a clean clone.
    previous = {"pilot": "smoke", "confirmation": "pilot", "adoption": "confirmation"}.get(panel)
    if previous:
        prior = json.loads((HERE / previous / "summary.json").read_bytes())
        assert prior["cases_sha256"] == digest(HERE / previous / "cases.jsonl.gz")
        assert prior["reference"] == reference()
        if panel == "adoption":
            assert prior["eligible"]
    verify_records(panel, rows)
    arms = expected_arms(panel)
    win = {name: offer_statistics(rows, name) for name in arms}
    over = {}
    for baseline in arms:
        if baseline == "partner":
            continue
        stats = paired(rows, "partner", baseline, adoption=panel == "adoption")
        stats["changes"] = compare_changes(rows, "partner", baseline)
        stats["matched_first_reply"] = first_recipients(rows, baseline)
        stats["by_seat"] = [
            paired(
                [r for r in rows if r["seat"] == s],
                "partner",
                baseline,
                adoption=panel == "adoption",
            )
            for s in range(4)
        ]
        lineups = {tuple(sorted(r["clockwise"])) for r in rows}
        stats["by_lineup"] = {
            "+".join(k): paired(
                [r for r in rows if tuple(sorted(r["clockwise"])) == k],
                "partner",
                baseline,
                adoption=panel == "adoption",
            )
            for k in sorted(lineups)
        }
        over["partner_minus_" + baseline] = stats
    changed = [
        w
        for r in rows
        for w in r["arms"]["partner"]["windows"]
        if w["learned_original"] != w["sent"]
    ]
    result = {
        "panel": panel,
        "boards": len({r["board"] for r in rows}),
        "games_per_arm": len(rows),
        "arms": win,
        "cases_sha256": digest(path),
        "locks": {a: lock(a) for a in arms},
        "contrasts": over,
        "actual_reroutes": len(changed),
        "accepted_reroutes": sum(w["accepted"] for w in changed),
        "bootstrap_draws": 20000,
        "bootstrap_seed": SEED,
    }
    d = over["partner_minus_default"]
    if panel == "adoption":
        result["deployment_criterion_met"] = d["ci95"][0] > -0.04
    else:
        ref = reference()
        result["reference"] = ref
        if panel == "confirmation":
            r = over["partner_minus_" + ref]
            result["eligible"] = bool(
                d["delta"] >= 0.04
                and r["delta"] >= 0.02
                and d["simultaneous"][0] > 0
                and r["simultaneous"][0] > 0
                and all(x["delta"] > 0 for x in d["by_lineup"].values())
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=["smoke", "pilot", "confirmation", "adoption"])
    args = parser.parse_args()
    summary = summarize(args.panel)
    p = HERE / args.panel / "summary.json"
    data = (json.dumps(summary, indent=2, allow_nan=False) + "\n").encode()
    if p.is_file():
        assert data == p.read_bytes()
    else:
        game.write_file(p, data)
    print(
        args.panel,
        {a: r["wins"] for a, r in summary["arms"].items()},
        summary.get("eligible", summary.get("deployment_criterion_met")),
    )
