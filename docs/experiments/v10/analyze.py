"""Recompute the V10 pilot tables from digest-checked runner receipts and cache."""

import argparse
import gzip
import itertools
import json
import statistics
from collections import Counter
from pathlib import Path

import numpy as np

from colonist_rl.v9_research import digest, read

STUDY = Path(__file__).resolve().parent
FIELDS = ("mixed", "strong", "human-style")


def load_panel(records, cache):
    manifest = read(records / "manifest.json")
    spec = manifest["spec"]
    results = read(records / "results.json")
    by_arm = {name: {} for name in spec["arms"]}
    for name, selector in spec["arms"].items():
        for board in spec["boards"]:
            binding = {
                "identity": manifest["identity"],
                "board": board,
                "policy": selector,
                "opponents": spec["opponent_lineup"],
                "max_game_steps": spec["max_game_steps"],
            }
            key = results["artifacts"][f"{name}/{board}"]
            assert digest(binding) == key
            block = read(cache / f"{key}.json")
            assert block["binding"] == binding
            seats = {r["seat"] for r in block["rows"] if r["board_seed"] == board}
            assert seats == set(range(4)) and len(block["rows"]) == 4
            by_arm[name].update({(board, row["seat"]): row for row in block["rows"]})
    return by_arm


def metrics(rows):
    rows = list(rows.values())
    closed = [r for r in rows if r["terminated"] and not r["truncated"] and type(r["won"]) is bool]
    cities = [r["first_focal_city_turn"] for r in rows if r["first_focal_city_turn"] is not None]

    def total(field):
        return sum(r[field] for r in rows)

    def ratio(left, right):
        return total(left) / total(right) if total(right) else None

    changes = Counter()
    for r in rows:
        changes.update(r.get("research_changes", {}))
        changes.update(r.get("trade_changes", {}))
    return {
        "games": len(rows),
        "wins": sum(r["won"] for r in closed),
        "unresolved": len(rows) - len(closed),
        "mean_final_vp": statistics.mean(r["victory_points"] for r in rows),
        "paid_per_acquired": ratio("focal_cards_paid", "focal_cards_acquired"),
        "deal_turns": total("focal_deal_turns"),
        "deal_turns_with_purchase": total("focal_deal_turns_with_later_purchase"),
        "purchase_fraction": ratio("focal_deal_turns_with_later_purchase", "focal_deal_turns"),
        "games_with_city": len(cities),
        "mean_first_city_turn": statistics.mean(cities) if cities else None,
        "decision_median_game_p95_ms": statistics.median(
            r["decision_latency_ms_p95"] for r in rows
        ),
        "quote_median_game_p95_ms": statistics.median(r["quote_latency_ms_p95"] for r in rows),
        "changes": dict(sorted(changes.items())),
    }


def board_counts(left, right):
    assert left.keys() == right.keys()
    counts = Counter()
    gained = lost = unresolved = 0
    for (board, seat), ref in left.items():
        cand = right[board, seat]
        if any(
            not r["terminated"] or r["truncated"] or type(r["won"]) is not bool for r in (ref, cand)
        ):
            unresolved += 1
            continue
        gained += cand["won"] and not ref["won"]
        lost += ref["won"] and not cand["won"]
        counts[board] += int(cand["won"]) - int(ref["won"])
    return counts, gained, lost, unresolved


def convolve(left, right):
    out = Counter()
    for x, a in left.items():
        for y, b in right.items():
            out[x + y] += a * b
    return out


def quantile(counts, probability):
    target = probability * sum(counts.values())
    seen = 0
    for x, n in sorted(counts.items()):
        seen += n
        if seen >= target:
            return x


def compare(fields):
    # Each field has the same number of physical layouts and four seats per layout.
    blocks = [board_counts(left, right) for left, right in fields]
    assert len({len(left) for left, _ in fields}) == 1
    assignments = sum(len(left) for left, _ in fields)
    unresolved = sum(f[3] for f in blocks)
    result = {"assignments": assignments, "unresolved_pairs": unresolved}
    if unresolved:
        return result
    delta = sum(sum(f[0].values()) for f in blocks)
    bootstrap = Counter({0: 1})
    flips = Counter({0: 1})
    for counts, _, _, _ in blocks:
        values = tuple(counts.values())
        boot_field = Counter(map(sum, itertools.product(values, repeat=len(values))))
        bootstrap = convolve(bootstrap, boot_field)
        for v in values:
            flips = convolve(flips, Counter((v, -v)))
    result.update(
        {
            "wins_gained": sum(f[1] for f in blocks),
            "wins_lost": sum(f[2] for f in blocks),
            "difference_pp": 100 * delta / assignments,
            "board_bootstrap_95_pp": [
                100 * quantile(bootstrap, p) / assignments for p in (0.025, 0.975)
            ],
            "board_sign_flip_p": sum(n for v, n in flips.items() if abs(v) >= abs(delta))
            / sum(flips.values()),
            "net_wins_by_board": {k: v for counts, *_ in blocks for k, v in sorted(counts.items())},
        }
    )
    return result


def price_diagnostic(panels):
    # Exploratory stratified bootstrap of the pooled purchase price. Resample all
    # four seats and both arms together for each physical board.
    rng = np.random.default_rng(610404)
    draws = np.zeros((20_000, 2, 2), dtype=int)
    for name in FIELDS:
        panel = panels[name]
        boards = sorted({b for b, _ in panel["reference"]})
        counts = np.array(
            [
                [
                    [
                        sum(panel[arm][board, seat][key] for seat in range(4))
                        for key in ("focal_cards_paid", "focal_cards_acquired")
                    ]
                    for arm in ("reference", "combined")
                ]
                for board in boards
            ]
        )
        draws += counts[rng.integers(len(boards), size=(len(draws), len(boards)))].sum(axis=1)
    price = draws[:, :, 0] / draws[:, :, 1]
    return np.quantile(price[:, 1] - price[:, 0], [0.025, 0.975]).tolist()


def verify_reference(development):
    check = json.loads((STUDY / "reference-check.json").read_text())
    old = json.loads(
        gzip.decompress((STUDY / "records/pinned-reference-block.json.gz").read_bytes())
    )
    assert old["sha256"] == digest(old["payload"])
    assert digest(old["payload"]["binding"]) == check["original_block_digest"]
    for row in old["payload"]["rows"]:
        current = development["reference"][row["board_seed"], row["seat"]]
        assert all(row[key] == current[key] for key in check["keys_compared"])


def main(cache):
    panels = {f: load_panel(STUDY / "records" / f, cache) for f in ("development", *FIELDS)}
    dev = panels["development"]
    followup = load_panel(STUDY / "records/followup", cache)
    verify_reference(dev)
    confirmation = {
        arm: {k: v for f in FIELDS for k, v in panels[f][arm].items()}
        for arm in ("reference", "combined")
    }
    return {
        "development": {a: metrics(rows) for a, rows in dev.items()},
        "exploratory_followup": {
            "arms": {a: metrics(rows) for a, rows in followup.items()},
            "paired": {
                a: compare([(followup["reference"], rows)])
                for a, rows in followup.items()
                if a != "reference"
            },
            "combined_vs_trade": compare([(followup["trade"], followup["combined"])]),
        },
        "development_comparisons": {
            a: compare([(dev["reference"], rows)]) for a, rows in dev.items() if a != "reference"
        },
        "mechanism_controls": {
            f"{a}_vs_{b}": compare([(dev[b], dev[a])])
            for a, b in (("race", "solo"), ("trade", "cheap"), ("opening", "economy"))
        },
        "confirmation": {a: metrics(rows) for a, rows in confirmation.items()},
        "primary": compare([(panels[f]["reference"], panels[f]["combined"]) for f in FIELDS]),
        "exploratory_price_difference_board_bootstrap_95": price_diagnostic(panels),
        "fields": {
            f: {
                "reference": metrics(panels[f]["reference"]),
                "combined": metrics(panels[f]["combined"]),
                "paired": compare([(panels[f]["reference"], panels[f]["combined"])]),
            }
            for f in FIELDS
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    print(json.dumps(main(args.cache), indent=2, allow_nan=False))
