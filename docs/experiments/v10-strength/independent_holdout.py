"""Audit the frozen price-ladder holdout from an extracted archive of production game records.

From the repository root, extract artifacts/confirm-strength/receipts.tar.gz from this
study into an empty directory. Pass its records/ and cache/ directories as positional
arguments. Use --output for the machine-readable receipt, or omit it to print to stdout.
The local Git repository must contain the freeze and runtime commits recorded below.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import random
import statistics
import subprocess
import sys
import tarfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

import numpy as np

DEFAULT_REPO = Path(__file__).resolve().parents[3]
SUB = "docs/experiments/v10-strength"
COMMIT = "e087139edbf6aa8e5f8be842e551afc3a741a778"
SOURCE = "5567777606726ab42fd255256b31c5644ad119d023409de54bb4398a54d57697"
FIELDS = ("strong", "mixed", "human-style")
ARMS = ("reference", "candidate")
N = 64
SEATS = 4


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def digest(data):
    return sha(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def frozen(repo, name):
    return git(repo, "show", f"{COMMIT}:{SUB}/{name}")


def require(value, msg):
    if not value:
        raise ValueError(msg)


def source_hash(repo, commit):
    raw = git(repo, "archive", commit, "src/colonist_rl", "pyproject.toml")
    contents = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as bundle:
        for f in bundle.getmembers():
            name = Path(f.name)
            if f.isfile() and (
                name.suffix in {".py", ".json", ".pt", ".npz"} or f.name == "pyproject.toml"
            ):
                contents[f.name.removeprefix("src/colonist_rl/")] = sha(
                    bundle.extractfile(f).read()
                )
    return digest(contents)


def packet(path):
    raw = path.read_bytes()
    obj = json.loads(raw)
    require(
        set(obj) == {"sha256", "payload"} and obj["sha256"] == digest(obj["payload"]),
        f"invalid content address: {path}",
    )
    return obj["payload"], sha(raw)


def exact_sign_flip(deltas):
    # Positive subset-sum coefficients of the product of (1+x^a), for absolute nonzero board differences a.
    total_magnitude = sum(map(abs, deltas))
    counts = Counter(abs(c) for c in deltas if c)
    coefs = [1]
    for magnitude, multiplicity in counts.items():
        next_coefs = [0] * (len(coefs) + magnitude * multiplicity)
        for k in range(multiplicity + 1):
            factor = math.comb(multiplicity, k)
            for i, ways in enumerate(coefs):
                next_coefs[i + k * magnitude] += ways * factor
        coefs = next_coefs
    denom = 1 << sum(counts.values())
    require(sum(coefs) == denom, "invalid sign-flip total mass")
    target = abs(sum(deltas))
    numer = sum(n for i, n in enumerate(coefs) if abs(2 * i - total_magnitude) >= target)
    return Fraction(numer, denom)


def interval(matrix):
    rng = np.random.default_rng(552017)
    sums = np.zeros(40000, dtype=np.int64)
    for row in matrix:
        idx = rng.integers(len(row), size=(40000, len(row)))
        sums += np.array(row, dtype=np.int64)[idx].sum(axis=1)
    return np.percentile(sums * (100 / (SEATS * sum(map(len, matrix)))), [2.5, 97.5]).tolist()


def describe(field_rows):
    fields = [[(group["reference"], group["candidate"]) for group in field] for field in field_rows]
    metrics = {}
    for j, arm in enumerate(ARMS):
        records = [r for f in fields for group in f for r in group[j]]
        metrics[arm] = {
            "assignments": len(records),
            "wins": sum(r["won"] is True for r in records),
            "unresolved": sum(r["won"] is None for r in records),
            "decision_ms": statistics.median(r["decision_latency_ms_p95"] for r in records),
            "quote_ms": statistics.median(r["quote_latency_ms_p95"] for r in records),
        }
    result = {
        "arms": metrics,
        "latency_ratios": {
            kind: metrics["candidate"][kind + "_ms"] / metrics["reference"][kind + "_ms"]
            for kind in ("decision", "quote")
        },
    }
    pairs = [(ra, rb) for f in fields for a, b in f for ra, rb in zip(a, b, strict=True)]
    unresolved = sum(a["won"] is None or b["won"] is None for a, b in pairs)
    if unresolved:
        result["paired"] = {"unresolved": unresolved}
        return result
    gains = sum(b["won"] and not a["won"] for a, b in pairs)
    losses = sum(a["won"] and not b["won"] for a, b in pairs)
    board_deltas = [
        [sum(x["won"] for x in b) - sum(x["won"] for x in a) for a, b in f] for f in fields
    ]
    exact = exact_sign_flip([n for f in board_deltas for n in f])
    result["paired"] = {
        "gained": gains,
        "lost": losses,
        "difference_pp": 100 * (gains - losses) / len(pairs),
        "board_bootstrap_95_pp": interval(board_deltas),
        "board_sign_flip_p": float(exact),
        "board_sign_flip_exact": str(exact),
        "unresolved": 0,
    }
    return result


def verified_rows(path, binding, key, hashes):
    board = binding["board"]
    block, raw_sha = packet(path)
    require("cache/" + key not in hashes, "game block repeated")
    hashes["cache/" + key] = raw_sha
    require(
        block["binding"] == binding and len(block["rows"]) == 4,
        "block identity or cardinality",
    )
    rows = sorted(block["rows"], key=lambda row: row["seat"])
    require([row["seat"] for row in rows] == list(range(4)), "seat mismatch")
    for row in rows:
        require(
            row["board_seed"] == board and type(row["steps"]) is int and 0 <= row["steps"] <= 4000,
            "game assignment or cap",
        )
        resolved = (
            row["terminated"] is True
            and row["truncated"] is False
            and type(row["winner"]) is int
            and row["winner"] in range(4)
        )
        require(
            (not resolved and row["won"] is None)
            or (resolved and row["won"] is (row["winner"] == row["seat"])),
            "winner and focal seat disagree",
        )
        require(
            all(
                math.isfinite(row[k]) and row[k] >= 0
                for k in ("decision_latency_ms_p95", "quote_latency_ms_p95")
            ),
            "invalid latency row",
        )
    return rows


def verify(repo, records, cache):
    # Gate every read of live manifests, results, or game blocks on existence of the entire panel.
    require(
        all((records / f / "results.json").is_file() for f in FIELDS),
        "expected completed results for every field",
    )
    freeze_raw = frozen(repo, "confirm-strength-freeze.json")
    freeze = json.loads(freeze_raw)
    require(
        git(repo, "rev-parse", "--verify", COMMIT + "^{commit}").decode().strip() == COMMIT,
        "unexpected freeze commit",
    )
    require(
        freeze["runtime"]["source"] == SOURCE == source_hash(repo, freeze["source_commit"]),
        "unexpected package source",
    )
    require(
        freeze["boards_per_field"] == N and freeze["candidate"] == "v10", "wrong arm or panel size"
    )
    for name, expected in freeze["analysis_sha256"].items():
        require(
            sha(frozen(repo, name)) == expected == sha((repo / SUB / name).read_bytes()),
            f"analysis mismatch: {name}",
        )
    require(
        freeze["criteria"]
        == {
            "minimum_absolute_win_gain_pp": 5.0,
            "stratified_board_bootstrap_95_lower_strictly_above": 0.0,
            "board_sign_flip_p_at_most": 0.04,
            "max_unresolved": 0,
            "max_median_game_p95_ratio_per_latency_kind": 2.0,
            "bootstrap_draws": 40000,
            "bootstrap_rng": 552017,
        },
        "wrong qualification contract",
    )
    arms = {"reference": "v9-discard-value", "candidate": "v10"}
    lineup = {
        "strong": ["v9-discard-value"] * 3,
        "mixed": ["v9-discard-heuristic", "heuristic", "greedy_no_trade"],
        "human-style": ["human-tournament-v2", "v9-discard-value", "v9-discard-value"],
    }
    all_boards = random.Random(40691273).sample(range(2050000000, 2140000000), N * len(FIELDS))
    require(
        freeze["board_generator_seed"] == 40691273
        and len(set(all_boards)) == N * len(FIELDS)
        and set(all_boards).isdisjoint(freeze["prior_assigned_boards"]),
        "bad or overlapping boards",
    )
    hashes = {}
    all_records = []
    out_fields = {}
    for i, field in enumerate(FIELDS):
        raw = frozen(repo, f"inputs/confirm-strength/{field}.json")
        require(sha(raw) == freeze["manifests"][field + ".json"], "frozen input checksum mismatch")
        spec = json.loads(raw)
        require(
            spec["role"] == "confirmation"
            and spec["arms"] == arms
            and spec["reference"] == "reference"
            and spec["max_game_steps"] == 4000
            and spec["opponent_lineup"] == lineup[field],
            "wrong competition parameters",
        )
        require(
            spec["boards"] == all_boards[i * N : (i + 1) * N], "board order differs from freeze"
        )
        manifest, hashes[f"{field}/manifest"] = packet(records / field / "manifest.json")
        summary, hashes[f"{field}/results"] = packet(records / field / "results.json")
        require(
            manifest["identity"] == freeze["runtime"] and manifest["spec"] == spec,
            "runner manifest differs",
        )
        expected_keys = {}
        frows = []
        for board in spec["boards"]:
            game_blocks = {}
            for arm in ARMS:
                binding = {
                    "identity": freeze["runtime"],
                    "board": board,
                    "policy": arms[arm],
                    "opponents": lineup[field],
                    "max_game_steps": 4000,
                }
                key = digest(binding)
                expected_keys[f"{arm}/{board}"] = key
                path = cache / (key + ".json")
                game_blocks[arm] = verified_rows(path, binding, key, hashes)
            frows.append(game_blocks)
        require(
            summary["artifacts"] == expected_keys and set(summary["comparisons"]) == {"candidate"},
            "result does not bind every block",
        )
        field_metrics = describe([frows])
        actual = summary["comparisons"]["candidate"]
        p = field_metrics["paired"]
        require(
            actual["assignments"] == N * SEATS
            and actual["unresolved_pairs"] == p["unresolved"]
            and actual["resolved"] == (not p["unresolved"]),
            "count disagreement",
        )
        if not p["unresolved"]:
            require(
                actual["wins_gained"] == p["gained"]
                and actual["wins_lost"] == p["lost"]
                and math.isclose(
                    100 * actual["win_rate_difference"], p["difference_pp"], abs_tol=1e-12
                ),
                "field win discrepancy",
            )
        all_records.append(frows)
        out_fields[field] = field_metrics
    overall = describe(all_records)
    p = overall["paired"]
    ratios = overall["latency_ratios"]
    complete = not (p["unresolved"] or any(d["unresolved"] for d in overall["arms"].values()))
    checks = {
        "complete": complete,
        "effect_size": complete and p["difference_pp"] >= 5.0,
        "interval": complete and p["board_bootstrap_95_pp"][0] > 0.0,
        "sign_flip": complete and p["board_sign_flip_p"] <= 0.04,
        "decision_time": ratios["decision"] <= 2.0,
        "quote_time": ratios["quote"] <= 2.0,
    }
    verdict = all(checks.values())
    # Compare only after computing every outcome and check from the game records independently.
    # qualify() uses the project package for its separate receipt verification.
    sys.path[:0] = [str(repo / SUB), str(repo / "src")]
    from qualify import qualify

    original = qualify("confirm-strength", records, cache, freeze_commit=COMMIT)
    original["checks"] = {name: bool(value) for name, value in original["checks"].items()}
    require(
        original["freeze_commit"] == COMMIT
        and original["source"] == SOURCE
        and original["checks"] == checks
        and original["qualified"] == verdict,
        "published gate disagreement",
    )
    require(
        original["reference_wins"] == overall["arms"]["reference"]["wins"]
        and original["candidate_wins"] == overall["arms"]["candidate"]["wins"]
        and original["assignments_per_arm"] == N * SEATS * len(FIELDS),
        "published totals disagreement",
    )
    for k, v in original["paired"].items():
        require(np.allclose(v, p[k], atol=1e-12, rtol=0), "published paired difference: " + k)
    for k, v in ratios.items():
        require(
            math.isclose(v, original["latency_ratios"][k], abs_tol=1e-12),
            "published timing discrepancy",
        )
    return {
        "freeze_commit": COMMIT,
        "frozen_source_commit": freeze["source_commit"],
        "source": SOURCE,
        "frozen_manifest_sha256": sha(freeze_raw),
        "raw_game_blocks_verified": sum(k.startswith("cache/") for k in hashes),
        "raw_game_blocks_and_stage_files_sha256": digest(hashes),
        "fields": out_fields,
        "overall": overall,
        "checks": checks,
        "qualified": verdict,
        "published_qualification_agrees": True,
        "published_cli_json_note": "Original CLI raises TypeError on a NumPy boolean. Verified the unchanged qualify() result with scalar-only JSON conversion.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "records", type=Path, help="extracted records directory containing all three fields"
    )
    parser.add_argument(
        "cache", type=Path, help="extracted cache directory containing all 384 game blocks"
    )
    parser.add_argument(
        "--output", type=Path, help="save the verified JSON receipt (default: stdout)"
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=DEFAULT_REPO,
        help="Git checkout containing the frozen analysis",
    )
    args = parser.parse_args()
    receipt = verify(args.repo.resolve(), args.records.resolve(), args.cache.resolve())
    payload = json.dumps(receipt, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(payload)
    else:
        sys.stdout.write(payload)
