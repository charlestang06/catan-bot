"""Score completed root forks and the geographically separate repeated-use panel."""

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def read(panel):
    with gzip.open(HERE / (panel + ".jsonl.gz"), "rt") as stream:
        rows = [json.loads(line) for line in stream]
    offset = 918574000 if panel == "discovery" else 918574100
    assert [r["board"] for r in rows] == list(range(offset, offset + 32))
    return rows


def compare(pairs):
    return {
        "pairs": len(pairs),
        "control_wins": sum(a["wins"] for a, b in pairs),
        "candidate_wins": sum(b["wins"] for a, b in pairs),
        "gained": sum(b["wins"] and not a["wins"] for a, b in pairs),
        "lost": sum(a["wins"] and not b["wins"] for a, b in pairs),
        "control_site": sum("site_turns" in a["observed"] for a, b in pairs),
        "candidate_site": sum("site_turns" in b["observed"] for a, b in pairs),
        "control_city_within_two": sum(
            a["observed"].get("any_city_turns", 999) <= 2 for a, b in pairs
        ),
        "candidate_city_within_two": sum(
            b["observed"].get("any_city_turns", 999) <= 2 for a, b in pairs
        ),
    }


def analyze():
    discovery, validation = read("discovery"), read("validation")
    roots = [r for r in discovery if r["root"]]
    choices, selected, against = Counter(), Counter(), defaultdict(list)
    direct = defaultdict(list)
    examples = []
    sampled_futures = actions = branches = 0
    for row in roots:
        root = row["root"]
        distinct = {json.dumps(a, sort_keys=True) for a in root["choices"].values()}
        actions += len(distinct)
        choices.update(root["choices"].keys())
        winning = root["recommended"]
        selected[winning] += 1
        base = next(k for k, a in root["choices"].items() if a == root["base"])
        for future in row["pairs"]:
            sampled_futures += 1
            arms = future["arms"]
            branches += len(distinct)
            ref = arms[base]
            assert all(
                all(a == b for a, b in zip(ref["rolls"], run["rolls"])) for run in arms.values()
            )
            assert len({run["deck"] for run in arms.values()}) == 1
            assert all(run["first"] == root for run in arms.values())
            for k, run in arms.items():
                against[k].append((ref, run))
            for a, b in combinations(arms, 2):
                if a == "expansion" or b == "expansion":
                    other = b if a == "expansion" else a
                    direct[other].append((arms["expansion"], arms[other]))
            against["forecast_all"].append((ref, arms[winning]))
            if arms[winning]["trace"] != ref["trace"]:
                against["forecast_changed"].append((ref, arms[winning]))
        if winning != base:
            examples.append(
                {
                    "board": row["board"],
                    "turn": root["turn"],
                    "seat": root["seat"],
                    "table": root["table"],
                    "site": root["site"],
                    "hand": root["hand"],
                    "current": base,
                    "proposed": winning,
                    "scores": root["scores"],
                    "wins_v7": sum(f["arms"][base]["wins"] for f in row["pairs"]),
                    "wins_forecast": sum(f["arms"][winning]["wins"] for f in row["pairs"]),
                }
            )
    pairs = [(r["v7"], r["candidate"]) for r in validation]
    observed = {(a["seat"], a["table"]) for a, b in pairs}
    assert len(observed) == 8
    for a, b in pairs:
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        assert a["first"] == b["first"]
        if not b["changes"]:
            assert a["trace"] == b["trace"]
    diffs = {}
    for table in ("hybrid", "peer"):
        diffs[table] = [int(b["wins"]) - int(a["wins"]) for a, b in pairs if a["table"] == table]
    rng = np.random.default_rng(918575)
    boot = np.column_stack(
        [rng.choice(d, size=(20000, len(d)), replace=True) for d in diffs.values()]
    ).mean(axis=1)
    return {
        "first_decision": {
            "screened": len(discovery),
            "eligible_roots": len(roots),
            "distinct_root_actions": actions,
            "paired_futures": sampled_futures,
            "terminal_branches": branches,
            "available_by_project": choices,
            "recommended": selected,
            "relative_to_v7": {k: compare(v) for k, v in against.items()},
            "relative_to_expansion": {k: compare(v) for k, v in direct.items()},
            "first_three_forecast_swaps": examples[:3],
            "forecast_site_probability": (
                sum(r["root"]["settle_p_before_end_or_denial"] for r in roots) / len(roots)
            )
            if roots
            else None,
            "observed_if_force_expansion": sum(
                "site_turns" in f["arms"]["expansion"]["observed"]
                for r in roots
                for f in r["pairs"]
            ),
        },
        "repeated_use": {
            **compare(pairs),
            "changes": sum(len(b["changes"]) for a, b in pairs),
            "games_with_changes": sum(bool(b["changes"]) for a, b in pairs),
            "eligible_v7": sum(a["eligible"] for a, b in pairs),
            "eligible_candidate": sum(b["eligible"] for a, b in pairs),
            "paired_win_difference_pp": 100 * np.mean(list(diffs.values())),
            "stratified_bootstrap_95_pp": (100 * np.quantile(boot, [0.025, 0.975])).tolist(),
            "by_table": {
                table: compare([(a, b) for a, b in pairs if a["table"] == table]) for table in diffs
            },
            "known_point_final_v7": sum(min(10, a["scores"][a["seat"]]) for a, b in pairs)
            / len(pairs),
            "known_point_final_candidate": sum(min(10, b["scores"][b["seat"]]) for a, b in pairs)
            / len(pairs),
        },
        "sha256": {
            k: hashlib.sha256((HERE / k).read_bytes()).hexdigest()
            for k in ("validation.jsonl.gz", "discovery.jsonl.gz", "freeze.json")
        },
    }


if __name__ == "__main__":
    (HERE / "summary.json").write_text(json.dumps(analyze(), indent=2, allow_nan=False) + "\n")
