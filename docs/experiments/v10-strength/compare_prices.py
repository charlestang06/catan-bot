"""Compare the two price policies on three disjoint development panels, pairing four-seat boards."""

import argparse
import hashlib
import json
import tarfile
import tempfile
from pathlib import Path
from statistics import median

import numpy as np
from analyze import FIELDS, panel, sign_flip
from package_stage import collect

from colonist_rl.v9_research import digest

HERE = Path(__file__).resolve().parent
# Each pair pins all three complete field specifications and the simulator/runtime identity.
STAGES = {
    "screen5": (
        "763b09f6d54b5cccaf01c2d103ac7fd2d46b8a4700af931561fc6987e89c3e12",
        "8aa402c4c1f53942e96893e46870d9585d1884aec9a13fad04a568debc9752cc",
    ),
    "repeat-offers": (
        "597ac390100963601c4866545e54dde62304b4c4fea81f0cbc43f35e0eda11e2",
        "9047242ff71bcee0167c472afb0241214f0f19ebc608edea06fffde1de739389",
    ),
    "ladder-validation": (
        "27c2096b3001f9c61b58776eabcf00c27a014374cdb78d78798a23c4367d41ae",
        "d45350729a83d55346aa3f685fc330c547a05bd0dd33c68da4296c5f0a28e94d",
    ),
}
ARMS = {"reference": "v9-discard-value", "fast": "v10-fast-market", "ladder": "v10-ladder-market"}
COMPARISONS = (("fast", "reference"), ("ladder", "reference"), ("ladder", "fast"))
DRAWS, SEED = 40_000, 552017


def read_stage(stage, records, cache):
    # collect reproduces the complete runner results from all raw four-seat blocks.
    files, manifests, _ = collect(stage, records, cache)
    specs = {field: manifests[field]["spec"] for field in FIELDS}
    identity = manifests[FIELDS[0]]["identity"]
    if (digest(specs), digest(identity)) != STAGES[stage]:
        raise ValueError(f"{stage}: frozen inputs or runtime changed")
    cells = {}
    for field, spec in specs.items():
        if (
            spec["role"] != "development"
            or spec["reference"] != "reference"
            or any(spec["arms"].get(name) != selector for name, selector in ARMS.items())
        ):
            raise ValueError(f"{stage}/{field}: unexpected role or selector")
        data = panel(records / field, cache)
        seats = [(board, seat) for board in spec["boards"] for seat in range(4)]
        if any(set(data[arm]) != set(seats) for arm in ARMS):
            raise ValueError(f"{stage}/{field}: missing or extra assignments")
        cells[stage, field] = (spec["boards"], [[data[arm][key] for arm in ARMS] for key in seats])
    fingerprints = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    return cells, digest(fingerprints)


def load(stage, archives, records, cache):
    bundle = archives / stage / "receipts.tar.gz"
    if not bundle.exists():
        if records is None:
            raise FileNotFoundError(bundle)
        return read_stage(stage, records / stage, cache)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        with tarfile.open(bundle, "r:gz") as tar:
            if any(not member.isfile() for member in tar.getmembers()):
                raise ValueError(f"{stage}: expected only receipt files in archive")
            tar.extractall(root, filter="data")
        cells, receipt = read_stage(stage, root / "records", root / "cache")
    if records is not None and read_stage(stage, records / stage, cache)[1] != receipt:
        raise ValueError(f"{stage}: archive and original game receipts differ")
    return cells, receipt


def outcome(row):
    if row["terminated"] is True and row["truncated"] is False and type(row["won"]) is bool:
        return int(row["won"])
    return -1


def summarize(cells, keys, draws):
    games = [row for key in keys for row in cells[key][1]]
    n = len(games)
    result = {"boards": n // 4, "assignments_per_policy": n, "policies": {}, "paired": {}}
    for i, arm in enumerate(ARMS):
        rows = [r[i] for r in games]
        result["policies"][arm] = {
            "wins": sum(outcome(r) == 1 for r in rows),
            "unresolved": sum(outcome(r) < 0 for r in rows),
            "mean_vp": sum(r["victory_points"] for r in rows) / n,
            "median_game_decision_p95_ms": median(r["decision_latency_ms_p95"] for r in rows),
            "median_game_quote_p95_ms": median(r["quote_latency_ms_p95"] for r in rows),
        }
    for treatment, baseline in COMPARISONS:
        a, b = list(ARMS).index(treatment), list(ARMS).index(baseline)
        counts, gains, losses, unresolved = [], 0, 0, 0
        boot = np.zeros(DRAWS, dtype=int)
        for key in keys:
            rows = cells[key][1]
            left = np.array([outcome(row[a]) for row in rows])
            right = np.array([outcome(row[b]) for row in rows])
            unresolved += int(((left < 0) | (right < 0)).sum())
            delta = left - right
            gains += int((delta == 1).sum())
            losses += int((delta == -1).sum())
            boards = delta.reshape(-1, 4).sum(axis=1)
            counts.extend(boards.tolist())
            boot += boards[draws[key]].sum(axis=1)
        contrast = {"unresolved_pairs": unresolved}
        if not unresolved:
            contrast.update(
                wins_gained=gains,
                wins_lost=losses,
                difference_pp=100 * sum(counts) / n,
                board_bootstrap_95_pp=np.quantile(100 * boot / n, [0.025, 0.975]).tolist(),
                board_sign_flip_p=sign_flip(counts),
            )
        result["paired"][f"{treatment}_minus_{baseline}"] = contrast
    return result


def analyze(archives, records=None, cache=None):
    if (records is None) != (cache is None):
        raise ValueError("supply both originals paths or neither")
    cells, fingerprints = {}, {}
    for stage in STAGES:
        stage_cells, fingerprints[stage] = load(stage, archives, records, cache)
        cells.update(stage_cells)
    all_boards = [board for boards, _ in cells.values() for board in boards]
    if len(set(all_boards)) != len(all_boards):
        raise ValueError("duplicate board anywhere in the selection panel")
    # Within each stage and opponent field every draw keeps all seats and treatments together.
    rng = np.random.default_rng(SEED)
    draws = {
        key: rng.integers(len(boards), size=(DRAWS, len(boards)))
        for key, (boards, _) in cells.items()
    }
    return {
        "role": "development",
        "selectors": ARMS,
        "receipt_set_sha256": fingerprints,
        "method": (
            f"Each field, stage and pooled estimate pairs identical board and focal seat. "
            f"The percentile interval resamples four-seat boards within stage and opponent field "
            f"({DRAWS} draws, seed {SEED}). The two-sided sign-flip test flips the sign of each "
            "whole board's win difference. P-values are exploratory and unadjusted. The earlier "
            "rebid and validate-both-sides runs reuse boards and contribute zero additional games."
        ),
        "overall": summarize(cells, cells, draws),
        "by_field": {f: summarize(cells, [k for k in cells if k[1] == f], draws) for f in FIELDS},
        "by_stage": {s: summarize(cells, [k for k in cells if k[0] == s], draws) for s in STAGES},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, default=HERE / "artifacts")
    parser.add_argument(
        "--records", type=Path, help="optional originals to verify or use before archiving"
    )
    parser.add_argument("--cache", type=Path, help="original content-addressed game blocks")
    args = parser.parse_args()
    print(json.dumps(analyze(args.archives, args.records, args.cache), indent=2, allow_nan=False))
