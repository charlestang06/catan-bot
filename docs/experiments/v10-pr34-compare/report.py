"""Verify 72 production blocks, calculate six paired comparisons, and archive the raw games."""

import argparse
import gzip
import hashlib
import io
import json
import math
import subprocess
import tarfile
from collections import Counter
from pathlib import Path
from statistics import mean, median

import numpy as np

from colonist_rl.v9_research import check_block, digest, identity, read

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FREEZE = "0000d28e90a8ca6e63d7010dcd32a673fe2db0a5"
FIELDS = ("strong", "mixed", "human-style")
NAMES = {
    "reference": "Pinned V9",
    "ladder": "Plain ladder",
    "forecast": "PR34 marginal pilot",
    "forecast_ladder": "Forecast ladder",
}
CONTRASTS = (
    ("forecast_ladder", "ladder"),
    ("forecast_ladder", "forecast"),
    ("forecast_ladder", "reference"),
    ("ladder", "forecast"),
    ("ladder", "reference"),
    ("forecast", "reference"),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def frozen(name):
    name = str((HERE / name).relative_to(REPO))
    return subprocess.check_output(["git", "show", f"{FREEZE}:{name}"], cwd=REPO)


def collect(records, cache):
    protocol = json.loads(frozen("protocol.json"))
    design = json.loads(frozen("design.json"))
    require(identity() == protocol["runtime"], "Report environment differs from playing runtime")
    for name, expected in protocol["frozen_inputs"].items():
        require(sha(frozen(name)) == expected, "Wrong frozen source: " + name)
    boards_seen = set()
    sources = {}
    games = {}
    executed = {}
    for field in FIELDS:
        raw = frozen(f"inputs/{field}.json")
        require(sha(raw) == design["manifests_sha256"][field], "Predeclared field design differs")
        spec = json.loads(raw)
        require(
            not boards_seen.intersection(spec["boards"]) and len(spec["boards"]) == 6,
            "Board reuse or panel size",
        )
        boards_seen.update(spec["boards"])
        field_dir = records / field
        for file in ("manifest.json", "results.json"):
            sources[f"records/{field}/{file}"] = field_dir / file
        manifest = read(field_dir / "manifest.json")
        require(
            manifest == {"identity": protocol["runtime"], "spec": spec},
            "Executed field spec differs",
        )
        results = read(field_dir / "results.json")
        require(
            len(results["artifacts"]) == 24 and len(set(results["artifacts"].values())) == 24,
            "Missing or duplicate field packets",
        )
        executed[field] = results["comparisons"]
        games[field] = {}
        for arm, selector in spec["arms"].items():
            require(selector == protocol["selectors"][arm]["selector"], "Selector differs")
            ordered = []
            for board in spec["boards"]:
                binding = {
                    "identity": protocol["runtime"],
                    "board": board,
                    "opponents": spec["opponent_lineup"],
                    "policy": selector,
                    "max_game_steps": spec["max_game_steps"],
                }
                key = digest(binding)
                require(results["artifacts"][f"{arm}/{board}"] == key, "Wrong board block address")
                path = cache / (key + ".json")
                block = read(path)
                check_block(block, binding)
                rows = sorted(block["rows"], key=lambda r: r["seat"])
                require([r["seat"] for r in rows] == list(range(4)), "Incomplete rotation")
                for r in rows:
                    require(
                        r["board_seed"] == board
                        and type(r["steps"]) is int
                        and 0 < r["steps"] <= spec["max_game_steps"],
                        "Invalid game assignment",
                    )
                    resolved = (
                        r["terminated"]
                        and not r["truncated"]
                        and type(r["winner"]) is int
                        and r["winner"] in range(4)
                    )
                    require(
                        (
                            resolved
                            and type(r["won"]) is bool
                            and r["won"] == (r["winner"] == r["seat"])
                        )
                        or (not resolved and r["won"] is None),
                        "Invalid winner or unresolved status",
                    )
                    forecast = protocol["selectors"][arm]["forecast"]
                    require(
                        ("hand_tracker" in r) == forecast, "Missing or unexpected forecast observer"
                    )
                    if forecast:
                        require(
                            r["hand_tracker"]["observers"] == [r["seat"]]
                            and r["hand_tracker"]["snapshots"] > 0
                            and r["hand_tracker"]["update_ms_total"] > 0,
                            "Tracker did not actually run for the focal observer",
                        )
                    for k in (
                        "decision_latency_ms_p95",
                        "quote_latency_ms_p95",
                        "gameplay_latency_seconds",
                    ):
                        require(math.isfinite(r[k]) and r[k] > 0, "Invalid timing")
                sources["cache/" + path.name] = path
                ordered.append(rows)
            games[field][arm] = ordered
    require(
        not boards_seen.intersection(json.loads(frozen("prior-board-ids.json"))),
        "Overlap with prior panel",
    )
    require(len(sources) == 78, "Expected 72 unique cache blocks and six runner receipts")
    return protocol, design, executed, games, sources


def resolved(r):
    return r["terminated"] and not r["truncated"] and type(r["won"]) is bool


def describe(rows):
    rows = list(rows)
    finished = [r for r in rows if resolved(r)]
    track = [r["hand_tracker"] for r in rows if "hand_tracker" in r]
    out = {
        "games": len(rows),
        "wins": sum(r["won"] for r in finished),
        "unresolved": len(rows) - len(finished),
        "mean_final_vp": mean(r["victory_points"] for r in rows),
        "median_game_p95_decision_ms": median(r["decision_latency_ms_p95"] for r in rows),
        "median_game_p95_quote_ms": median(r["quote_latency_ms_p95"] for r in rows),
        "median_gameplay_seconds": median(r["gameplay_latency_seconds"] for r in rows),
        "tracker_games": len(track),
        "median_tracker_ms_per_game": median(t["update_ms_total"] for t in track)
        if track
        else None,
        "median_tracker_game_time_pct": median(
            0.1 * r["hand_tracker"]["update_ms_total"] / r["gameplay_latency_seconds"]
            for r in rows
            if "hand_tracker" in r
        )
        if track
        else None,
        "tracker_totals": {
            k: sum(t[k] for t in track)
            for k in ("observer_card_updates", "public_posts", "explicit_replies", "snapshots")
        },
        "policy_counters": dict(
            sum((Counter(r.get("trade_changes", {})) for r in rows), Counter())
        ),
    }
    for k in (
        "focal_quote_calls",
        "focal_offers",
        "focal_offers_accepted",
        "focal_cards_paid",
        "focal_cards_acquired",
        "focal_deal_turns",
        "focal_deal_turns_with_later_purchase",
    ):
        out[k] = sum(r[k] for r in rows)
    out["offers_filled_pct"] = (
        100 * out["focal_offers_accepted"] / out["focal_offers"] if out["focal_offers"] else None
    )
    out["cards_paid_per_acquired"] = (
        out["focal_cards_paid"] / out["focal_cards_acquired"]
        if out["focal_cards_acquired"]
        else None
    )
    out["net_cards_per_game"] = (out["focal_cards_acquired"] - out["focal_cards_paid"]) / len(rows)
    return out


def sign_flip(deltas):
    totals = Counter({0: 1})
    for d in deltas:
        new = Counter()
        for value, num in totals.items():
            new[value + d] += num
            new[value - d] += num
        totals = new
    return sum(n for k, n in totals.items() if abs(k) >= abs(sum(deltas))) / sum(totals.values())


def paired(chunks):
    gained = lost = unresolved = 0
    segments = []
    for new, old in chunks:
        board_deltas = []
        for nr, orr in zip(new, old, strict=True):
            d = 0
            for a, b in zip(nr, orr, strict=True):
                require(
                    (a["board_seed"], a["seat"]) == (b["board_seed"], b["seat"]), "Mismatched seat"
                )
                if not resolved(a) or not resolved(b):
                    unresolved += 1
                    continue
                gained += a["won"] and not b["won"]
                lost += b["won"] and not a["won"]
                d += int(a["won"]) - int(b["won"])
            board_deltas.append(d)
        segments.append(board_deltas)
    total = 4 * sum(len(s) for s in segments)
    output = {"assignments": total, "unresolved": unresolved}
    if unresolved:
        return output
    rng = np.random.default_rng(12041934)
    draws = np.zeros(20000, dtype=int)
    for field in segments:
        samples = rng.integers(0, len(field), size=(20000, len(field)))
        draws += np.asarray(field)[samples].sum(axis=1)
    flat = [d for field in segments for d in field]
    output.update(
        gained=int(gained),
        lost=int(lost),
        difference_pp=100 * (gained - lost) / total,
        board_bootstrap_95_pp=np.quantile(100 * draws / total, [0.025, 0.975]).tolist(),
        board_sign_flip_p=sign_flip(flat),
        board_deltas=segments,
    )
    return output


def summarize(games, fields):
    return {
        "arms": {
            a: describe(r for f in fields for board in games[f][a] for r in board) for a in NAMES
        },
        "paired": {
            a + "_minus_" + b: paired([(games[f][a], games[f][b]) for f in fields])
            for a, b in CONTRASTS
        },
    }


def checks(overall, rule):
    arms = overall["arms"]
    focal = arms["forecast_ladder"]
    ref = arms["reference"]
    primary = overall["paired"]["forecast_ladder_minus_ladder"]
    return {
        "completed_every_arm": all(d["games"] == 72 and not d["unresolved"] for d in arms.values()),
        "primary_gain": primary.get("difference_pp", float("-inf"))
        >= rule["minimum_paired_advantage_vs_plain_ladder_pp"],
        "pilot_win_floor": focal["wins"] - arms["forecast"]["wins"]
        >= rule["minimum_additional_wins_vs_marginal_pilot"],
        "v9_win_floor": focal["wins"] - ref["wins"] >= rule["minimum_additional_wins_vs_pinned_v9"],
        "decision_latency": focal["median_game_p95_decision_ms"]
        / ref["median_game_p95_decision_ms"]
        <= rule["maximum_pooled_median_game_p95_decision_ratio_vs_pinned_v9"],
        "quote_latency": focal["median_game_p95_quote_ms"] / ref["median_game_p95_quote_ms"]
        <= rule["maximum_pooled_median_game_p95_quote_ratio_vs_pinned_v9"],
    }


def archive(target, sources):
    with (
        target.open("wb") as f,
        gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as z,
        tarfile.open(fileobj=z, mode="w") as t,
    ):
        for name, path in sorted(sources.items()):
            raw = path.read_bytes()
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            t.addfile(info, io.BytesIO(raw))


def render(out):
    overall = out["overall"]
    primary = overall["paired"]["forecast_ladder_minus_ladder"]
    line = (
        "The forecast ladder passes the prespecified development screen and advances to an independent confirmation."
        if out["advance_to_confirmation"]
        else "The forecast ladder did not pass the prespecified development screen."
    )
    if primary["unresolved"]:
        finding = f"The primary contrast has {primary['unresolved']} unresolved pairs."
    else:
        lo, hi = primary["board_bootstrap_95_pp"]
        finding = (
            f"The forecast ladder won {overall['arms']['forecast_ladder']['wins']}/72 "
            f"and the plain ladder won {overall['arms']['ladder']['wins']}/72. "
            f"Switching to forecast hands gained {primary['gained']} wins and lost {primary['lost']}, "
            f"a paired difference of {primary['difference_pp']:+.2f} percentage points "
            f"(95% board interval {lo:+.2f} to {hi:+.2f}, exact p = {primary['board_sign_flip_p']:.4f})."
        )
    pieces = [
        "# Forecast hand estimates on the qualified price ladder",
        "",
        finding + " " + line,
        "",
        (
            "The production runner played every policy in all four focal seats on each of 18 fresh boards. "
            "Six boards used three pinned V9 opponents, six used the mixed field and six used the tournament-trained proxy field. "
            "These are independent physical boards with paired seat rotations. All policies use the same 4,000-step limit."
        ),
        "",
        "| Field | Pinned V9 | Plain ladder | PR34 marginal pilot | Forecast ladder |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for field, obj in [*out["fields"].items(), ("All fields", overall)]:
        pieces.append(
            "| "
            + field
            + " | "
            + " | ".join(f"{obj['arms'][a]['wins']}/{obj['arms'][a]['games']}" for a in NAMES)
            + " |"
        )
    pieces.extend(
        [
            "",
            "## Matched outcomes",
            "",
            (
                "Each contrast follows the listed order. A gain is a win in the first arm and a loss in the second on the same board and focal seat. "
                "The 95% percentile interval resamples complete boards within opponent fields. The exact two-sided sign-flip test reverses each whole board’s net winning-seat change."
            ),
            "",
            "| Field | Contrast | Gained / lost | Difference, pp | 95% interval, pp | Exact p |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for label, obj in [("All fields", overall), *out["fields"].items()]:
        for a, b in CONTRASTS:
            r = obj["paired"][a + "_minus_" + b]
            name = NAMES[a] + " minus " + NAMES[b]
            if r["unresolved"]:
                pieces.append(f"| {label} | {name} | {r['unresolved']} unresolved | — | — | — |")
                continue
            lo, hi = r["board_bootstrap_95_pp"]
            pieces.append(
                f"| {label} | {name} | {r['gained']} / {r['lost']} | {r['difference_pp']:+.2f} | {lo:+.2f} to {hi:+.2f} | {r['board_sign_flip_p']:.4f} |"
            )
    pieces.extend(
        [
            "",
            "## Timing and market activity",
            "",
            (
                "Decision and quote columns are medians of each game’s focal 95th-percentile call time. Gameplay measures the complete four-seat game. "
                "Tracker time covers its updates, market events and snapshots. Tracker work can occur during other measured operations."
            ),
            "",
            "| Policy | Decision p95, ms | Quote p95, ms | Gameplay, seconds | Tracker, ms/game | Tracker share | Mean final VP | Unresolved |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for a, s in overall["arms"].items():
        ms = "—" if not s["tracker_games"] else f"{s['median_tracker_ms_per_game']:.1f}"
        pct = "—" if not s["tracker_games"] else f"{s['median_tracker_game_time_pct']:.1f}%"
        pieces.append(
            f"| {NAMES[a]} | {s['median_game_p95_decision_ms']:.2f} | {s['median_game_p95_quote_ms']:.2f} | {s['median_gameplay_seconds']:.2f} | {ms} | {pct} | {s['mean_final_vp']:.2f} | {s['unresolved']} |"
        )
    pieces.extend(
        [
            "",
            "| Policy | Submitted offers | Settled | Fill rate | Cards paid per acquired | Net outgoing-trade cards/game |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for a, s in overall["arms"].items():
        pieces.append(
            f"| {NAMES[a]} | {s['focal_offers']} | {s['focal_offers_accepted']} | {s['offers_filled_pct']:.1f}% | {s['cards_paid_per_acquired']:.3f} | {s['net_cards_per_game']:+.3f} |"
        )
    pieces.extend(
        [
            "",
            "## Decision and provenance",
            "",
            (
                "The fixed screening rule required all games to resolve, a pooled advantage of at least five percentage points over the plain ladder, "
                "at least as many wins as the pilot and pinned V9, and decision and quote timing each within twice pinned V9. "
                "Exact p-values and intervals are descriptive at this stage. The predeclared next-stage requirement for an advancing candidate uses fresh boards and α = 0.01 against both controls."
            ),
            "",
            "| Condition | Met |",
            "| --- | --- |",
        ]
    )
    for k, v in out["screen_checks"].items():
        pieces.append(f"| {k.replace('_', ' ')} | {'Yes' if v else 'No'} |")
    pieces.extend(
        [
            "",
            (
                f"Source commit `{out['source_commit']}`. The pre-play freeze is `{FREEZE}`, with runtime source `{out['package_source']}`. "
                f"All {len(out['receipt_sha256']) - 6} four-seat game packets and six runner manifest/results packets are preserved. "
                "Individual seats of one board share board-level randomness. Each field has six independent boards. "
                "The comparison measures simulated play against the named opponents. [Design](design.json) · [Frozen runtime and selectors](protocol.json) · [Prespecified screening rule](screening-rule.json) · [Statistics and per-field timing](summary.json) · [Original game packets](receipts.tar.gz)"
            ),
            "",
            "To reproduce from the repository’s pinned environment, extract the receipt archive to a fresh directory and use the study script.",
            "",
            "```sh",
            "export PYTHONPATH=src PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1",
            "study=docs/experiments/v10-pr34-compare",
            "mkdir -p runs/verify-forecast-ladder",
            'tar -xzf "$study/receipts.tar.gz" -C runs/verify-forecast-ladder',
            '.venv/bin/python "$study/report.py" runs/verify-forecast-ladder/records runs/verify-forecast-ladder/cache --output runs/verify-forecast-ladder/report',
            "```",
            "",
        ]
    )
    return "\n".join(pieces)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("records", type=Path)
    ap.add_argument("cache", type=Path)
    ap.add_argument("--output", type=Path, default=HERE)
    args = ap.parse_args()
    protocol, design, executed, games, sources = collect(args.records, args.cache)
    overall = summarize(games, FIELDS)
    fields = {f: summarize(games, [f]) for f in FIELDS}
    for f in FIELDS:
        for arm in ("ladder", "forecast", "forecast_ladder"):
            orig = executed[f][arm]
            result = fields[f]["paired"][arm + "_minus_reference"]
            require(
                orig["assignments"] == result["assignments"]
                and orig["unresolved_pairs"] == result["unresolved"],
                "Runner assignment disagreement",
            )
            if not result["unresolved"]:
                require(
                    (orig["wins_gained"], orig["wins_lost"]) == (result["gained"], result["lost"])
                    and math.isclose(
                        orig["win_rate_difference"] * 100, result["difference_pp"], abs_tol=1e-10
                    ),
                    "Runner outcome disagreement",
                )
    verdict = checks(overall, json.loads(frozen("screening-rule.json")))
    out = {
        "freeze_commit": FREEZE,
        "source_commit": protocol["source_commit"],
        "package_source": protocol["runtime"]["source"],
        "gates": design["statistics"],
        "fields": fields,
        "overall": overall,
        "screen_checks": verdict,
        "advance_to_confirmation": all(verdict.values()),
        "receipt_sha256": {k: sha(v.read_bytes()) for k, v in sorted(sources.items())},
    }
    args.output.mkdir(exist_ok=True, parents=True)
    archive(args.output / "receipts.tar.gz", sources)
    (args.output / "summary.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    (args.output / "REPORT.md").write_text(render(out))
    print(
        json.dumps(
            {
                "primary": overall["paired"]["forecast_ladder_minus_ladder"],
                "checks": verdict,
                "advance": all(verdict.values()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
