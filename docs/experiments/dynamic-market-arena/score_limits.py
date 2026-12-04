"""Score the three registered restrictions against their common full-policy control."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

import limits
import numpy as np
import score

HERE = Path(__file__).resolve().parent
BOARD_START = 497620000
BOARDS = 512
VARIANTS = tuple(limits.ADDITIONS)
INDEXES = range(0, BOARDS, 2)
KEYS = (
    "index",
    "board_seed",
    "chance_seed",
    "arm",
    "focal",
    "field",
    "roster",
    "profile",
    "initial_board_sha256",
    "initial_deck_sha256",
)


def source_hashes(base, variant):
    return {
        k: hashlib.sha256(v).hexdigest() for k, v in limits.variant_sources(base, variant).items()
    }


def restricted_rows(directories, archive):
    if archive:
        with gzip.open(archive, "rt") as f:
            for line in f:
                record = json.loads(line)
                yield record["variant"], record["game"]
    else:
        for i in INDEXES:
            for variant in VARIANTS:
                with gzip.open(directories[variant] / f"{i:04d}-dynamic.json.gz", "rt") as f:
                    yield variant, json.load(f)


def verify_comparison(full, row, variant, fingerprints):
    if full["field"] not in ("v9", "tournament") or any(row[k] != full[k] for k in KEYS):
        raise ValueError(f"assignment, board or deck mismatch for {variant}/{full['index']}")
    if row["source"] != {**full["source"], "files": {**full["source"]["files"], **fingerprints}}:
        raise ValueError(f"source mismatch for {variant}/{full['index']}")
    focal = row["focal"]
    for entry in row["quote_journal"]:
        _, owner, ordinal, seats, _, get, *_ = entry
        if owner != focal:
            continue
        if (
            variant == "first_invited"
            and len(seats) != 1
            or variant == "one_submission"
            and ordinal != 1
            or variant == "one_requested_card"
            and sum(get) != 1
        ):
            raise ValueError(f"{variant} violated its registered restriction")
    score.validate_journal(row)
    if (
        len(row["points"]) != 4
        or not all(type(v) is int and v >= 0 for v in row["points"])
        or (row["winner"] is None) != row["censored"]
        or row["winner"] is not None
        and (row["winner"] not in range(4) or row["points"][row["winner"]] < 10)
    ):
        raise ValueError("winner and final VP disagree")
    rolls = dict(row["rolls"])
    ordinary = dict(full["rolls"])
    common = rolls.keys() & ordinary.keys()
    if (
        len(rolls) != len(row["rolls"])
        or not common
        or any(rolls[t] != ordinary[t] for t in common)
    ):
        raise ValueError("indexed dice rolls disagree")
    return len(common)


def focal_transfers(row):
    """Count cards paid/acquired by the focal player on either side of settled deals."""
    seat = row["focal"]
    sent = got = 0
    for _, owner, _, _, give, get, _, settled, _ in row["quote_journal"]:
        if settled is None:
            continue
        if seat == owner:
            sent += sum(give)
            got += sum(get)
        elif seat == settled:
            sent += sum(get)
            got += sum(give)
    return sent, got


def compare(pairs):
    output = score.summarize(pairs)
    translations = {"stock": "restricted", "dynamic": "full"}
    for metric in output["metrics"].values():
        for old, new in translations.items():
            for suffix in ("total", "per_game"):
                metric[f"{new}_{suffix}"] = metric.pop(f"{old}_{suffix}")
    output["latency"] = {translations[k]: v for k, v in output["latency"].items()}
    for old, new in translations.items():
        output[f"{new}_censored"] = output.pop(f"{old}_censored")
    values = np.array([[focal_transfers(r) for r in p] for p in pairs], dtype=np.int64)
    delta = values[:, 1] - values[:, 0]
    samples = score.weights(pairs) @ delta / len(pairs)
    intervals = np.quantile(samples, [0.025, 0.975], axis=0)
    for j, name in enumerate(("focal_domestic_cards_given", "focal_domestic_cards_received")):
        amounts = values.sum(axis=0)[:, j]
        output["metrics"][name] = {
            "restricted_total": int(amounts[0]),
            "full_total": int(amounts[1]),
            "restricted_per_game": float(amounts[0] / len(pairs)),
            "full_per_game": float(amounts[1] / len(pairs)),
            "difference_per_game": float(delta[:, j].mean()),
            "paired_95": intervals[:, j].tolist(),
        }
    return output


def compute(primary, rows, base):
    primary_pairs, sources, _ = score.validate_series(primary, BOARD_START, BOARDS)
    parity = json.loads((HERE / "checks.json").read_text())["stock_parity"]["source"]
    expected = {
        **parity["files"],
        "release": parity["release"],
        "engine": parity["engine"],
        **limits.EXPECTED,
    }
    if sources != expected:
        raise ValueError("primary release differs from frozen stock parity and full-policy source")
    hashes = {v: source_hashes(base, v) for v in VARIANTS}
    pairs = {v: [] for v in VARIANTS}
    matched_turns = Counter()
    labeled = []
    for i in INDEXES:
        full = primary_pairs[i][1]
        for expected_variant in VARIANTS:
            record = next(rows, None)
            if record is None or record[0] != expected_variant:
                raise ValueError(f"missing restricted game {expected_variant}/{i}")
            name, row = record
            matched_turns[name] += verify_comparison(full, row, name, hashes[name])
            pairs[name].append((row, full))
            labeled.append({"variant": name, "game": row})
    if next(rows, None) is not None:
        raise ValueError("extra games in restriction archive")
    comparisons = {}
    for variant, joined in pairs.items():
        comparisons[variant] = {
            "common_dice_turns": matched_turns[variant],
            "overall": compare(joined),
            "field": {
                f: compare([p for p in joined if p[0]["field"] == f]) for f in ("v9", "tournament")
            },
            "profile": {
                s: compare([p for p in joined if p[0]["profile"] == s])
                for s in ("first_accept", "proposer_selects")
            },
        }
    return labeled, {
        "format": "dynamic-market-restrictions-1",
        "physical_boards": len(INDEXES),
        "restricted_games": len(labeled),
        "unique_full_policy_controls": len(INDEXES),
        "estimate_direction": "full minus restricted",
        "source": sources,
        "variant_source_files": hashes,
        "analysis_source_sha256": {
            path: hashlib.sha256((HERE / path).read_bytes()).hexdigest()
            for path in ("limits.py", "score_limits.py", "score.py")
        },
        "bootstrap_resamples": score.BOOTSTRAPS,
        "bootstrap_seed": score.RNG_SEED,
        "comparisons": comparisons,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--primary", type=Path, required=True, help="main game directory or JSONL.gz archive"
    )
    for name in VARIANTS:
        parser.add_argument(
            "--" + name.replace("_", "-"), dest=name, type=Path, help="variant game directory"
        )
    parser.add_argument(
        "--variants-archive",
        type=Path,
        help="read labeled rows from this JSONL.gz instead of the individual directories",
    )
    parser.add_argument(
        "--base",
        type=Path,
        default=HERE.parents[2] / "src/colonist_rl",
        help="frozen full policy directory",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--archive",
        type=Path,
        help="write labeled restricted game rows in deterministic order to JSONL.gz",
    )
    args = parser.parse_args()
    directories = {v: getattr(args, v) for v in VARIANTS}
    if args.variants_archive:
        if any(directories.values()):
            parser.error("choose either the archive or the three game directories")
    elif not all(directories.values()):
        parser.error("provide all three variant game directories or --variants-archive")
    labeled, result = compute(
        args.primary, restricted_rows(directories, args.variants_archive), args.base
    )
    if args.archive:
        with (
            args.archive.open("wb") as f,
            gzip.GzipFile(fileobj=f, mode="wb", filename="", mtime=0) as out,
        ):
            for record in labeled:
                out.write(
                    json.dumps(record, separators=(",", ":"), sort_keys=True).encode() + b"\n"
                )
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
