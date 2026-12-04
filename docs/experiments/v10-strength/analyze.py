"""Verify runner receipts and compare matched full-game wins with boards as the sample unit."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np

from colonist_rl.v9_research import check_block, digest, read

FIELDS = ("strong", "mixed", "human-style")


def panel(path, cache):
    manifest = read(path / "manifest.json")
    results = read(path / "results.json")
    spec = manifest["spec"]
    arms = {}
    for name, selector in spec["arms"].items():
        rows = {}
        for board in spec["boards"]:
            binding = {
                "identity": manifest["identity"],
                "board": board,
                "policy": selector,
                "opponents": spec["opponent_lineup"],
                "max_game_steps": spec["max_game_steps"],
            }
            key = digest(binding)
            if results["artifacts"][f"{name}/{board}"] != key:
                raise ValueError("Source or board assignment mismatch")
            artifact = read(cache / f"{key}.json")
            check_block(artifact, binding)
            rows.update({(board, r["seat"]): r for r in artifact["rows"]})
        arms[name] = rows
    return arms


def stats(rows):
    complete = [
        r for r in rows if r["terminated"] and not r["truncated"] and type(r["won"]) is bool
    ]
    actions = Counter()
    for row in rows:
        actions.update(row.get("research_changes", {}))
        actions.update(row.get("trade_changes", {}))
    return {
        "n": len(rows),
        "wins": sum(int(r["won"]) for r in complete),
        "unresolved": len(rows) - len(complete),
        "vp": np.mean([r["victory_points"] for r in rows]),
        "median_p95_ms": median(r["decision_latency_ms_p95"] for r in rows),
        "median_quote_p95_ms": median(r["quote_latency_ms_p95"] for r in rows),
        "changes": dict(actions),
    }


def sign_flip(counts):
    ways = Counter({0: 1})
    for n in counts:
        updated = Counter()
        for before, draws in ways.items():
            updated[before + n] += draws
            updated[before - n] += draws
        ways = updated
    target = abs(sum(counts))
    return sum(n for x, n in ways.items() if abs(x) >= target) / sum(ways.values())


def paired(sets):
    segments, gains, losses, unresolved = [], 0, 0, 0
    for left, right in sets:
        assert left.keys() == right.keys()
        boards = Counter()
        for (board, seat), a in left.items():
            b = right[board, seat]
            if any(
                r["truncated"] or not r["terminated"] or type(r["won"]) is not bool for r in (a, b)
            ):
                unresolved += 1
                continue
            gains += b["won"] and not a["won"]
            losses += a["won"] and not b["won"]
            boards[board] += int(b["won"]) - int(a["won"])
        segments.append(list(boards.values()))
    if unresolved:
        return {"unresolved": unresolved}
    assert len({len(b) for b in segments}) == 1
    values = sum(segments, [])
    rng = np.random.default_rng(552017)
    bootstrap = np.zeros(40_000)
    for segment in segments:
        bootstrap += rng.choice(segment, size=(len(bootstrap), len(segment))).mean(axis=1)
    ci = np.quantile(25 * bootstrap / len(segments), [0.025, 0.975])
    return {
        "gained": gains,
        "lost": losses,
        "difference_pp": 25 * sum(values) / len(values),
        "board_bootstrap_95_pp": list(ci),
        "board_sign_flip_p": sign_flip(values),
        "unresolved": 0,
    }


def analyze(records, cache):
    panels = {f: panel(records / f, cache) for f in FIELDS}
    reference = "reference"
    answer = {}
    for arm in panels[FIELDS[0]]:
        rows = [r for f in FIELDS for r in panels[f][arm].values()]
        answer[arm] = {
            "overall": stats(rows),
            "paired": paired([(panels[f][reference], panels[f][arm]) for f in FIELDS]),
            "fields": {f: stats(list(panels[f][arm].values())) for f in FIELDS},
        }
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.records, args.cache), indent=2, allow_nan=False))
