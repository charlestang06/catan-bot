"""Freeze a matched four-policy development panel before loading the new playing source."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
UPSTREAM = "495f76ff1eb5903e37fa20c77867590186a7d277"
QUALIFIED = "5de898abb58b79f29b84b1f1f40aeef535178bbe"
FREEZE = "e087139edbf6aa8e5f8be842e551afc3a741a778"
FIELDS = ("strong", "mixed", "human-style")
ARMS = {
    "reference": "v9-discard-value",
    "ladder": "v10-ladder",
    "forecast": "v10-hand-forecast",
    "forecast_ladder": "v10-ladder-forecast",
}


def save(path, value):
    content = (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()
    if path.exists() and path.read_bytes() != content:
        raise ValueError(f"Existing frozen file differs: {path}")
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def board_ids(row):
    ids = set()
    if isinstance(row, dict):
        for key, value in row.items():
            if key in {"board", "board_seed"} and type(value) is int:
                ids.add(value)
            elif key in {
                "boards",
                "board_ids",
                "board_seeds",
                "prior_assigned_boards",
                "seeds",
            } and isinstance(value, list):
                ids.update(v for v in value if type(v) is int)
            if isinstance(value, dict):
                ids.update(board_ids(value))
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                for v in value:
                    ids.update(board_ids(v))
    return ids


def main():
    audit = {}
    all_used = set()
    boards = Random(1204202634).sample(range(1_465_000_000, 1_466_000_000), 18)
    pattern = re.compile(rb"(?<!\d)(?:" + b"|".join(str(n).encode() for n in boards) + rb")(?!\d)")
    paths = (
        ("upstream_pr34", REPO / "docs/experiments"),
        (
            "qualified_experiments",
            Path("/private/tmp/colonist-v10-qualified/docs/experiments/v10-strength"),
        ),
        (
            "personalized_experiments",
            Path("/private/tmp/colonist-v10-opponent-ladder/docs/experiments/v10-strength/inputs"),
        ),
        ("shared_strength_cache", Path("/private/tmp/colonist-strength-cache")),
        ("other_v10_research_cache", Path("/private/tmp/colonist-v10-results-cache")),
        ("full_prior_stage_records", Path("/private/tmp/colonist-strength-records")),
    )
    for label, path in paths:
        if not path.is_dir():
            raise ValueError(f"Missing prior source {label}")
        ids, n = set(), 0
        for file in path.rglob("*.json"):
            if file.is_relative_to(HERE):
                continue
            raw = file.read_bytes()
            if pattern.search(raw):
                raise ValueError(f"Preselected seed appeared before the new study: {file}")
            if any(field in raw for field in (b'"board', b'"seeds"', b'"prior_assigned_boards"')):
                ids.update(board_ids(json.loads(raw)))
            n += 1
        audit[label] = {"json_files": n, "board_ids": len(ids)}
        all_used.update(ids)
    if set(boards) & all_used or len(set(boards)) != 18:
        raise ValueError("Prior or repeated board")
    saved_prior = save(HERE / "prior-board-ids.json", sorted(all_used))
    manifests = {}
    for i, field in enumerate(FIELDS):
        historical = subprocess.check_output(
            [
                "git",
                "show",
                f"{FREEZE}:docs/experiments/v10-strength/inputs/confirm-strength/{field}.json",
            ],
            cwd=REPO,
        )
        old = json.loads(historical)
        spec = {
            "version": 1,
            "role": "development",
            "hypothesis": "Does the qualified ladder gain by using PR34 forecast hand marginals?",
            "reference": "reference",
            "arms": ARMS,
            "boards": boards[6 * i : 6 * i + 6],
            "opponent_lineup": old["opponent_lineup"],
            "max_game_steps": old["max_game_steps"],
        }
        manifests[field] = save(HERE / "inputs" / (field + ".json"), spec)
    pre = {
        "role": "Development screening only. A positive result requires fresh independent confirmation before selection.",
        "arms": ARMS,
        "integrations": {
            "upstream_pr34": UPSTREAM,
            "qualified_ladder": QUALIFIED,
            "base_selector_bridge": "e7ca17149ab27abd9086d3c0ccdd00e0d75aa8df",
            "bridge_package_source": "3bcbea3e0a7dde36378b76812ea163ea2cea3ccad9809a4f301a64411ef392bd",
        },
        "candidate": "Use original qualified ladder purchase goals, price eligibility, selection, survivor ordering and hand-dependent calculations with PR34 observer-specific marginal samples for eligible forecast seats. The final playing source and exact policy identities must be frozen before any assignment runs.",
        "parent_field_freeze": FREEZE,
        "arms_per_board": 4,
        "seats": [0, 1, 2, 3],
        "boards_per_field": 6,
        "boards_total": 18,
        "assignments_per_arm": 72,
        "games": 288,
        "board_generation": {
            "algorithm": "random.Random(seed).sample(range(start, stop), 18); consecutive six per field",
            "seed": 1204202634,
            "start": 1465000000,
            "stop": 1466000000,
        },
        "fields": FIELDS,
        "manifests_sha256": manifests,
        "prior_inventory": audit,
        "prior_board_ids_sha256": saved_prior,
        "prior_board_ids": len(all_used),
        "prior_overlap": [],
        "primary": "forecast_ladder minus ladder on all 72 paired (board, focal seat) assignments.",
        "other_contrasts": "All other unordered pairs reported descriptively, including forecast ladder vs PR34 marginal pilot, both against pinned V9, and the plain ladder vs the marginal pilot.",
        "statistics": {
            "cluster": "physical board, all 4 focal seats paired",
            "bootstrap": "20000 draws, seed 12041934, resample boards within each field independently and inclusively; percentile 95%. Equal weights by assignment; six boards per field.",
            "test": "Exact two-sided sign reversal of each whole-board net win delta; zeros included, all assignments paired.",
            "unresolved": "Report counts per arm and pair. Suppress incomplete paired estimates.",
            "latency": "Median per-game focal p95 action and outgoing quote milliseconds; also median gameplay duration and forecast tracking counters.",
            "inference": "Descriptive development intervals, no repeated-look claim. No interactions or tuning after reveals.",
        },
    }
    save(HERE / "design.json", pre)


if __name__ == "__main__":
    main()
