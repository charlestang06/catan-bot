"""Score the next rival purchase after an observed paid road or domestic trade response."""

import argparse
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "arena"))
import native

KINDS = ("BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD", "END_TURN")
SPLITS = {"development": (811412, 16), "holdout": (811413, 32)}


def capture(slot):
    seat = slot["seat"]
    roots = []
    paid = []
    seen = set()
    counts = Counter()

    class Record(native.ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            ctx = view.context
            if ctx.kind == "PLAY_TURN" and not ctx.free_roads and action.kind in KINDS:
                paid.append(
                    (ctx.version, ctx.turn_number, view.player_id, action.kind, action.target)
                )
            is_road = ctx.kind == "PLAY_TURN" and not ctx.free_roads and action.kind == "BUILD_ROAD"
            is_trade = ctx.kind == "TRADE_RESPONSE" and ctx.offer is not None
            status = action.kind
            accessible = view.player_id == seat and (is_road or is_trade)
            take = accessible and counts[status] < 5 and (ctx.turn_number, status) not in seen
            result = super().step(driver, view, action)
            if take:
                counts[status] += 1
                seen.add((ctx.turn_number, status))
                entry = {
                    "version": ctx.version,
                    "turn": ctx.turn_number,
                    "kind": status,
                    "rival": (seat + 1) % 4 if is_road else ctx.offer.proposer,
                    "due": ctx.turn_number + int(is_road),
                    "action_target": action.target,
                    "before": observation_to_dict(view)["observation"],
                }
                if is_road:
                    # Observe only the focal seat immediately after paying for the edge.
                    entry["after"] = observation_to_dict(driver.env.observe(seat))["observation"]
                for source in ("before", "after"):
                    if source in entry:
                        entry[source].pop("board")
                roots.append(entry)
            return result

    with patch.dict(native.ARENA, {"ChanceTape": Record}):
        result = native.native_game(slot)
    for row in roots:
        row["first"] = next(
            (
                [kind, target]
                for v, turn, s, kind, target in paid
                if v > row["version"] and turn == row["due"] and s == row["rival"]
            ),
            None,
        )
    return {
        **slot,
        "end": result["end"],
        "geometry": observation_to_dict(native.ARENA["corrected_game"]().reset(slot["board"]))[
            "observation"
        ]["board"],
        "roots": roots,
    }


def decode(payload, board):
    return view_from_dict(
        {
            "format": "colonist-rl.observation",
            "version": 1,
            "observation": dict(payload, board=board),
        }
    )


def predict(rows):
    from colonist_rl.planner.rival_purchase import forecast_rival_purchase

    forecasts = []
    for board in rows:
        for root in board["roots"]:
            v = decode(root["before"], board["geometry"])
            road = root["kind"] == "BUILD_ROAD"
            rival = root["rival"]
            if road:
                before = forecast_rival_purchase(v, rival, rolls=1)
                after = forecast_rival_purchase(
                    decode(root["after"], board["geometry"]), rival, rolls=1
                )
            else:
                offer = v.context.offer
                before = forecast_rival_purchase(v, rival, required=offer.give)
                after = (
                    before
                    if root["kind"] == "REJECT_TRADE"
                    else forecast_rival_purchase(
                        v, rival, required=offer.give, give=offer.give, receive=offer.receive
                    )
                )
            first = root["first"]
            if first is None:
                continue
            item = {
                "board": board["board"],
                "version": root["version"],
                "kind": root["kind"],
                "truth": first,
                "support": [before.support, after.support],
            }
            for key, f in (("before", before), ("after", after)):
                item[key] = [f.probability(k) for k in KINDS]
                item[key + "_exact"] = f.probability(*first) if first[1] is not None else None
                choices = [
                    (p, -site, site)
                    for kind, site, p in f.purchases
                    if kind == first[0] and site is not None
                ]
                item[key + "_site"] = max(choices)[2] if choices else None
            forecasts.append(item)
    return forecasts


def summarize(training, testing):
    prior = defaultdict(Counter)
    for board in training:
        for root in board["roots"]:
            if root["first"] is not None:
                prior[root["kind"]][root["first"][0]] += 1
    groups = {}
    for kind in ("ALL", "BUILD_ROAD", "ACCEPT_TRADE", "REJECT_TRADE"):
        observed = [r for r in testing if kind in ("ALL", r["kind"])]
        rows = [r for r in observed if all(r["support"])]
        scores = {}
        for label in ("frequency", "before", "after"):
            brier, correct = [], []
            for r in rows:
                empirical = prior[r["kind"]]
                probs = (
                    [(empirical[k] + 1) / (sum(empirical.values()) + len(KINDS)) for k in KINDS]
                    if label == "frequency"
                    else r[label]
                )
                assert math.isclose(sum(probs), 1, abs_tol=1e-8)
                y = KINDS.index(r["truth"][0])
                brier.append(sum((p - (i == y)) ** 2 for i, p in enumerate(probs)))
                correct.append(probs.index(max(probs)) == y)
            scores[label] = {
                "brier": sum(brier) / len(rows) if rows else None,
                "top_kind": sum(correct),
            }
        # Repeated decisions from a game share both chance and opponents.
        # Form paired differences per game and resample inside its field/seat assignment.
        differences = defaultdict(list)
        for r in rows:
            y = KINDS.index(r["truth"][0])
            gap = sum(
                (p - (i == y)) ** 2 - (q - (i == y)) ** 2
                for i, (p, q) in enumerate(zip(r["after"], r["before"], strict=True))
            )
            differences[r["board"]].append(gap)
        rng = np.random.default_rng(81141319)
        totals, samples = np.zeros(4000), np.zeros(4000)
        for cell in range(8):
            bundles = [differences.get(811413000 + j, ()) for j in range(cell, 32, 8)]
            picks = rng.integers(0, len(bundles), (4000, len(bundles)))
            totals += np.array([sum(bundle) for bundle in bundles])[picks].sum(axis=1)
            samples += np.array([len(bundle) for bundle in bundles])[picks].sum(axis=1)
        interval = (
            np.quantile(totals[samples > 0] / samples[samples > 0], [0.025, 0.975]).tolist()
            if (samples > 0).any()
            else []
        )
        settlements = [r for r in rows if r["truth"][0] == "BUILD_SETTLEMENT"]
        groups[kind] = {
            "paired_after_minus_before_brier95": interval,
            "settlement_site_if_purchase_kind_known": {
                "correct": sum(r["after_site"] == r["truth"][1] for r in settlements),
                "total": len(settlements),
            },
            "labeled": len(observed),
            "supported": len(rows),
            "actual": dict(Counter(r["truth"][0] for r in rows)),
            "scores": scores,
        }
    return groups


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("capture", "run", "check", "replay"))
    p.add_argument("--stage", choices=tuple(SPLITS), default="holdout")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    schedule = native.PANEL["schedule"](*SPLITS[args.stage])
    out = HERE / (args.stage + ".jsonl.gz")
    if args.mode == "capture":
        rows = native.parallel(capture, schedule, args.workers)
        native.write_rows(out, rows)
        return
    if args.mode == "replay":
        rows = native.read_rows(out)
        for i in (0, 1):
            assert native.encode(capture(schedule[i])) == native.encode(rows[i])
        return
    training = native.read_rows(HERE / "development.jsonl.gz")
    test = native.read_rows(HERE / "holdout.jsonl.gz")
    raw = predict(test)
    summary = summarize(training, raw)
    for stage, data in (("development", training), ("holdout", test)):
        assert [
            {k: r[k] for k in ("board", "field", "chance", "seat", "layout")} for r in data
        ] == native.PANEL["schedule"](*SPLITS[stage])
        assert all(r["end"]["points"][r["end"]["winner"]] >= 10 for r in data)
    if args.mode == "run":
        native.write_rows(HERE / "purchase-predictions.jsonl.gz", raw)
        native.dump(HERE / "metrics.json", summary)
    assert raw == native.read_rows(
        HERE / "purchase-predictions.jsonl.gz"
    ) and summary == native.read(HERE / "metrics.json")
    print(summary, flush=True)


if __name__ == "__main__":
    main()
