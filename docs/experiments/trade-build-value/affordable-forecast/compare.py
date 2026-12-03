"""Pair the affordability-conditioned arm with the frozen trial's identical assignments."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
GAMEPLAY = HERE.parent / "gameplay"
ROOT = HERE.parents[3]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, error):
    if not condition:
        raise ValueError(error)


def require_digest(path, expected):
    require(digest(path) == expected, f"frozen source SHA-256 mismatch: {path}")


def frozen_sources():
    lock_path = HERE / "lock.json"
    lock = json.loads(lock_path.read_bytes())
    parent_lock_path = GAMEPLAY / "inference-lock.json"
    expected = {"protocol.json", "ranker.py", "run.py", parent_lock_path.name}
    require(set(lock) == expected, "incomplete follow-up source lock")
    for name, sha in lock.items():
        require_digest(parent_lock_path if name == parent_lock_path.name else HERE / name, sha)
    parent = json.loads(parent_lock_path.read_bytes())
    for name, sha in parent["files"].items():
        require_digest(ROOT / name, sha)
    baseline = parent["engine_and_v5"]
    policy = HERE.parents[1] / "second-tournament-replay"
    require_digest(policy / "policy-identity.json", baseline["policy_manifest_sha256"])
    require_digest(policy / "continuation-protocol.json", baseline["continuation_protocol_sha256"])
    policy_identity = json.loads((policy / "policy-identity.json").read_bytes())
    require_digest(policy / "policy-source.tar.gz", policy_identity["archive_sha256"])
    require(policy_identity["catanatron"] == baseline["engine"]["commit"], "engine pin differs")
    boards = json.loads((GAMEPLAY / "boards.json").read_bytes())
    require(boards["baseline"] == baseline, "parent board and source identity differ")
    return lock, boards["boards"], len(parent["files"])


def assignments(panel, manifest):
    boards = {int(b): spec for b, spec in manifest.items() if spec["panel"] == panel}
    target = {198965909} if panel == "smoke" else set(range(198966000, 198966064))
    require(target <= boards.keys(), "specified follow-up boards missing from the frozen panel")
    slots = {}
    for b, spec in boards.items():
        require(
            sorted(s["seat"] for s in spec["slots"]) == [0, 1, 2, 3], ("invalid frozen seats", b)
        )
        for slot in spec["slots"]:
            slots[b, slot["seat"]] = (spec["layout"], slot["clockwise"], slot["chance"])
    return slots, {k: v for k, v in slots.items() if k[0] in target}


def validated_rows(path, expected, stamp_name, stamp):
    seen = set()
    for row in rows(path):
        key = row["board"], row["seat"]
        require(key in expected, ("unexpected board and seat", path, key))
        require(key not in seen, ("duplicate board and seat", path, key))
        require(row[stamp_name] == stamp, ("source identity", path, key))
        require(
            (row["layout"], row["clockwise"], row["chance"]) == expected[key],
            ("frozen layout, lineup or chance differs", path, key),
        )
        seen.add(key)
        yield key, row
    require(
        seen == expected.keys(),
        ("missing board and seat", path, sorted(expected.keys() - seen)[:5]),
    )


def rows(path):
    with gzip.open(path, "rt") as stream:
        for line in stream:
            yield json.loads(line)


def terms(o):
    return [o["recipient"], o["give"], o["receive"]]


def check_prices(decision):
    kinds = ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD")
    old, new = (decision["choices"][name] for name in ("original", "conditioned"))
    require(old["terms"][1:] != new["terms"][1:], "recipient-only change at a fixed price")
    require(
        old["score"] >= new["score"], "recorded original price does not win before conditioning"
    )
    require(
        new["score_conditioned"] >= old["score_conditioned"],
        "recorded conditioned price does not win",
    )
    for choice in (old, new):
        p = np.asarray(choice["p"])
        delta = np.asarray(choice["delta_by_kind"])
        payable = set(choice["immediately_payable"])
        require(payable <= set(kinds), "unknown affordable build kind")
        np.testing.assert_allclose(p.sum(), 1.0, rtol=0, atol=1e-12)
        retained = np.array([*(kind in payable for kind in kinds), True])
        adjusted = np.where(retained, p, 0.0)
        adjusted /= adjusted.sum()
        np.testing.assert_allclose(adjusted, choice["p_conditioned"], rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            [p @ delta, adjusted @ delta],
            [choice["payoff"], choice["payoff_conditioned"]],
            rtol=0,
            atol=1e-12,
        )


def first_change(row, full):
    masked = row["arm"]
    for a, b in zip_longest(masked["offers"], full["offers"]):
        assert a is not None and b is not None, "one policy abstained before any ranking difference"
        assert (a["trace_before"], a["turn"]) == (b["trace_before"], b["turn"])
        if terms(a) != terms(b):
            assert a["extra"] and b["extra"]
            desc = row["deviations_vs_original"][str(a["turn"])]
            assert desc["choices"]["original"]["terms"] == terms(b)
            assert desc["choices"]["conditioned"]["terms"] == terms(a)
            check_prices(desc)
            return {
                "board": row["board"],
                "seat": row["seat"],
                "turn": a["turn"],
                "decision": desc,
                "conditioned": a,
                "original": b,
                "conditioned_win": masked["won"],
                "original_win": full["won"],
            }
        assert a["accepted"] == b["accepted"]
    assert masked["trace"] == full["trace"] and masked["winner"] == full["winner"]


def compare(panel):
    lock, manifest, source_count = frozen_sources()
    reference_slots, target_slots = assignments(panel, manifest)
    path = HERE / f"{panel}.jsonl.gz"
    reference_path = GAMEPLAY / panel / "cases.jsonl.gz"
    records = dict(validated_rows(path, target_slots, "source", lock))
    refs = ("full", "learned", "v5", "terms", "prior")
    games = defaultdict(list)
    changes = []
    latency, wins, accepted, offers = [], Counter(), 0, 0
    for key, original in validated_rows(
        reference_path, reference_slots, "lock", lock["inference-lock.json"]
    ):
        if key not in records:
            continue
        row = records.pop(key)
        for field in ("layout", "clockwise", "chance", "setup"):
            assert row[field] == original[field], (key, field)
        arm = row["arm"]
        assert arm["winner"] in (0, 1, 2, 3) and arm["won"] == (arm["winner"] == key[1])
        wins["conditioned"] += int(arm["won"])
        for name in refs:
            wins[name] += int(original["arms"][name]["won"])
        games[key[0]].append(
            (key[1], {name: int(arm["won"]) - int(original["arms"][name]["won"]) for name in refs})
        )
        changed = first_change(row, original["arms"]["full"])
        if changed is not None:
            changes.append(changed)
        latency.extend(arm["latencies"])
        offers += len(arm["offers"])
        accepted += sum(o["accepted"] for o in arm["offers"])
    require(not records and set(games) == {b for b, _ in target_slots}, "incomplete paired sample")
    assert all(sorted(s for s, _ in group) == [0, 1, 2, 3] for group in games.values())
    boards = sorted(games)
    draws = np.random.default_rng(198969019).integers(len(boards), size=(20000, len(boards)))
    pairs = {}
    for name in refs:
        blocks = np.array([sum(d[name] for _, d in games[b]) / 4 for b in boards])
        discord = Counter(d[name] for group in games.values() for _, d in group)
        pairs[name] = {
            "conditioned_only": discord[1],
            "reference_only": discord[-1],
            "win_difference": float(blocks.mean()),
            "board_ci95": np.quantile(blocks[draws].mean(axis=1), [0.025, 0.975]).tolist(),
        }
    assert all(changes[i]["board"] <= changes[i + 1]["board"] for i in range(len(changes) - 1))
    summary = {
        "boards": len(boards),
        "assignments": 4 * len(boards),
        "wins": dict(wins),
        "conditioned_minus": pairs,
        "first_differing_games": len(changes),
        "first_change_acceptance": {
            "conditioned": sum(c["conditioned"]["accepted"] for c in changes),
            "original": sum(c["original"]["accepted"] for c in changes),
        },
        "example": changes[0] if changes else None,
        "offers": offers,
        "accepted": accepted,
        "windows": len(latency),
        "proposal_latency_ms_p50_p95": np.quantile(latency, [0.5, 0.95]).tolist(),
    }
    (HERE / f"{panel}-comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    receipt = {
        "panel": panel,
        "first_board": boards[0],
        "last_board": boards[-1],
        "verified_assignments": len(target_slots),
        "verified_parent_assignments": len(reference_slots),
        "paired_seats": [0, 1, 2, 3],
        "parent_source_files_checked": source_count,
        "followup_lock_sha256": digest(HERE / "lock.json"),
        "parent_lock_sha256": lock["inference-lock.json"],
        "followup_cases_sha256": digest(path),
        "reference_cases_sha256": digest(reference_path),
        "first_offer_divergences": len(changes),
        "identical_terminal_traces": len(target_slots) - len(changes),
        "comparison_sha256": digest(HERE / f"{panel}-comparison.json"),
    }
    (HERE / f"{panel}-verification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(panel, len(boards), dict(wins), pairs["full"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("smoke", "confirmation"))
    compare(parser.parse_args().panel)
