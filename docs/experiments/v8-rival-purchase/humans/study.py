"""Validate the frozen public rival purchase forecast against archived human decisions."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner.rival_purchase import forecast_rival_purchase
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.settlement_sites import connected_settlement_sites

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DATA = ROOT / "datasets/stac-decisions-v1"
ORIGINAL = HERE.parents[1] / "v8-destination-race/humans/decisions.jsonl.gz"
KINDS = ("BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD", "END_TURN")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture(split, cases):
    folder = DATA / split
    manifest = json.loads((folder / "manifest.json").read_bytes())
    for path, digest in manifest["file_sha256"].items():
        assert sha(folder / path) == digest
    games = {g["game_id"]: g["native_stop_reason"] for g in manifest["games"]}
    indexed = {r["root"]: r for r in cases if r["split"] == split}
    rows = []
    by_turn = defaultdict(list)
    last_turn = {}
    previous = {}
    with (
        gzip.open(folder / "decisions.jsonl.gz") as ds,
        gzip.open(folder / "labels.jsonl.gz") as ls,
    ):
        for d, l in zip(map(json.loads, ds), map(json.loads, ls), strict=True):
            assert d["id"] == l["id"]
            if d["kind"] != "ordinary":
                continue
            raw = d["observation"]["observation"]
            ctx = raw["context"]
            game, t, seat = d["game_id"], ctx["turn_number"], raw["player_id"]
            last_turn[game] = t
            move = l["human_action"]
            kind = l["human_action_kind"]
            if ctx["kind"] == "PLAY_TURN" and not ctx["free_roads"] and kind in KINDS:
                assert move and move["kind"] == kind and ctx["turn_owner"] == seat
                by_turn[game, t, seat].append((d["id"], kind, move["target"]))
            if d["id"] in indexed:
                case = indexed[d["id"]]
                view = view_from_dict(d["observation"])
                assert (game, t, seat, ctx["version"]) == (
                    case["game"],
                    case["turn"],
                    case["seat"],
                    case["version"],
                )
                prev_v, prev_t, prev_p, prev_move, paid = previous[game]
                assert (prev_v + 1, prev_t, prev_p, paid) == (ctx["version"], t, seat, True)
                assert (prev_move["kind"], prev_move["target"]) == ("BUILD_ROAD", case["edge"])
                rival = (seat + 1) % len(view.players)
                q = forecast_rival_purchase(view, rival, rolls=1)
                probs = [q.probability(k) for k in KINDS]
                assert not q.support or abs(sum(probs) - 1) < 1e-8
                sites = [(p, -v, v) for k, v, p in q.purchases if k == "BUILD_SETTLEMENT"]
                connected = connected_settlement_sites(
                    view.board, view.buildings, view.roads, rival
                )
                pips = board_production(view.board).pips
                geometry = max(connected, key=lambda v: (pips[v].sum(), -v), default=None)
                rows.append(
                    {
                        "split": split,
                        "game": game,
                        "root": d["id"],
                        "turn": t,
                        "focal": seat,
                        "rival": rival,
                        "road": case["edge"],
                        "nominated_site": case["site"],
                        "strict": d["strict_public_prefix"],
                        "previous_eight_turn_complete": case["complete"],
                        "support": q.support,
                        "forecast": probs,
                        "first_settlement_pick": max(sites)[2] if sites else None,
                        "connected_sites": list(connected),
                        "highest_pip_site": geometry,
                    }
                )
            previous[game] = (
                ctx["version"],
                t,
                seat,
                move,
                ctx["kind"] == "PLAY_TURN" and ctx["has_rolled"] and not ctx["free_roads"],
            )
    assert len(rows) == len(indexed)
    for r in rows:
        due = r["turn"] + 1
        purchases = by_turn[r["game"], due, r["rival"]]
        if purchases:
            label_id, kind, site = purchases[0]
            r.update(label_id=label_id, truth=[kind, site], status="labeled")
        else:
            terminal = games[r["game"]] == "terminal"
            status = "ended_before_purchase" if terminal else "truncated_before_purchase"
            # No silently skipped intervening player turn is permitted.
            assert last_turn[r["game"]] <= due
            r.update(label_id=None, truth=None, status=status)
    return rows


def score(rows, frequency):
    if not rows:
        return {"scored": 0}
    losses = {}
    scores = {}
    for model in ("frequency", "forecast"):
        values = np.asarray([frequency if model == "frequency" else r["forecast"] for r in rows])
        truth = np.array([KINDS.index(r["truth"][0]) for r in rows])
        losses[model] = ((values - np.eye(len(KINDS))[truth]) ** 2).sum(axis=1)
        scores[model] = {
            "brier": float(losses[model].mean()),
            "top_kind": int((values.argmax(axis=1) == truth).sum()),
        }
    diff = losses["forecast"] - losses["frequency"]
    games = sorted({r["game"] for r in rows})
    grouped = [
        np.asarray([d for d, r in zip(diff, rows, strict=True) if r["game"] == g]) for g in games
    ]
    rng = np.random.default_rng(81141319)
    picks = rng.integers(0, len(games), (10_000, len(games)))
    counts = np.array([len(g) for g in grouped])
    totals = np.array([sum(g) for g in grouped])
    boot = totals[picks].sum(axis=1) / counts[picks].sum(axis=1)
    sites = [r for r in rows if r["truth"][0] == "BUILD_SETTLEMENT"]
    return {
        "scored": len(rows),
        "games": len(games),
        "class_counts": dict(Counter(r["truth"][0] for r in rows)),
        "scores": scores,
        "model_minus_frequency": float(diff.mean()),
        "paired95_game_interval": np.quantile(boot, [0.025, 0.975]).tolist(),
        "conditional_settlement_site": {
            "pips_baseline_correct": sum(r["highest_pip_site"] == r["truth"][1] for r in sites),
            "unique_connected_site": sum(len(r["connected_sites"]) == 1 for r in sites),
            "correct_joint_type_and_site": sum(
                r["forecast"].index(max(r["forecast"])) == 0
                and r["first_settlement_pick"] == r["truth"][1]
                for r in sites
            ),
            "correct": sum(r["first_settlement_pick"] == r["truth"][1] for r in sites),
            "supported_nonzero_site": sum(r["first_settlement_pick"] is not None for r in sites),
            "observed": len(sites),
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    with gzip.open(ORIGINAL) as f:
        cases = [r for r in map(json.loads, f) if r["cohort"] == "road"]
    development = capture("development", cases)
    holdout = capture("holdout", cases)
    counts = Counter(r["truth"][0] for r in development if r["truth"] is not None)
    frequency = [(counts[k] + 1) / (sum(counts.values()) + len(KINDS)) for k in KINDS]
    test = [r for r in holdout if r["truth"] is not None and r["support"]]
    last = {r["label_id"]: r for r in test}
    summary = {
        "source_sha256": {
            str(s.relative_to(ROOT)): sha(s)
            for s in (
                ORIGINAL,
                DATA / "development/manifest.json",
                DATA / "holdout/manifest.json",
                ROOT / "src/colonist_rl/planner/rival_purchase.py",
            )
        },
        "purchase_order": KINDS,
        "development_frequency": frequency,
        "coverage": {
            split: {
                "games": len({r["game"] for r in group}),
                "nominations": len(group),
                "strict_public": sum(r["strict"] for r in group),
                "status": dict(Counter(r["status"] for r in group)),
                "no_hand_support": sum(not r["support"] for r in group),
                "one_turn_labels_from_old_censored_cohort": sum(
                    r["truth"] is not None and not r["previous_eight_turn_complete"] for r in group
                ),
            }
            for split, group in (("development", development), ("holdout", holdout))
        },
        "development_outcomes": dict(counts),
        "holdout": score(test, frequency),
        "holdout_strict": score([r for r in test if r["strict"]], frequency),
        "holdout_distinct_decisions": score(list(last.values()), frequency),
    }
    summary = json.loads(json.dumps(summary))
    raw = b"".join(
        json.dumps(r, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        for r in development + holdout
    )
    f = HERE / "forecasts.jsonl.gz"
    out = HERE / "summary.json"
    if args.mode == "run":
        f.write_bytes(gzip.compress(raw, mtime=0))
        out.write_text(json.dumps(summary, indent=2) + "\n")
    assert gzip.decompress(f.read_bytes()) == raw and json.loads(out.read_bytes()) == summary
    print(summary["coverage"], summary["holdout"], summary["holdout_distinct_decisions"])


if __name__ == "__main__":
    main()
