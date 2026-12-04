"""Independently rescore the screened boards and every paired purchase from the journals."""

import argparse
import json
from collections import Counter
from pathlib import Path
from runpy import run_path
from statistics import mean

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES

HERE = Path(__file__).resolve().parent
panel = run_path(str(HERE / "study.py"))
DOMAIN, FIELDS = panel["DOMAIN"], panel["FIELDS"]
matched, parent = panel["matched"], panel["parent"]
dump, read_rows, selection, sha, sources = (
    panel[k] for k in ("dump", "read_rows", "selection", "sha", "sources")
)


def root_outcome(root, trials):
    v = view_from_dict(root["observation"])
    turn, seat, target = v.context.turn_number, root["seat"], root["target"]
    quote = matched.price(v, target)
    assert quote == root["price"]
    board = root["board"]
    counts = Counter()
    faces, fates, earned = {}, Counter(), Counter()
    for i, pair in enumerate(trials):
        settle, card = pair["settlement"], pair["card"]
        assert pair["seed"] == parent.arena["_key"](DOMAIN, board, seat, i, 1)
        assert settle["deck"] == card["deck"]
        assert all(x == y for x, y in zip(settle["rolls"], card["rolls"]))
        assert settle["site"] == {
            "status": "exact_focal",
            "turn": turn,
            "seat": seat,
            "vertex": target,
        }
        for arm in (settle, card):
            assert arm["points"][arm["winner"]] >= 10
        a, b = settle["winner"] == seat, card["winner"] == seat
        counts["settle_wins"] += a
        counts["card_wins"] += b
        counts["card_only_wins"] += b and not a
        counts["settle_only_wins"] += a and not b
        face = card["card_drawn"]
        by_face = faces.setdefault(face, Counter())
        by_face.update({"pairs": 1, "settle_wins": int(a), "card_wins": int(b)})
        site = card["site"]
        fates[site["status"] if site else "open_at_end"] += 1
        arrival = site["turn"] if site and site["status"] == "exact_focal" else None
        counts["recovered_eventually"] += arrival is not None
        counts["recovered_by_two"] += arrival is not None and arrival <= turn + 8
        stop = min(
            settle["turn"], card["turn"], turn + 8, arrival if arrival is not None else turn + 8
        )
        common_rolls = {t for t, _ in card["rolls"]}
        for payment in settle["site_income"]:
            if payment["turn"] <= stop and payment["turn"] in common_rolls:
                earned.update(payment["paid"])
        for trade in settle["port_exchanges"]:
            if trade["turn"] <= stop and trade["turn"] not in (
                arrival,
                settle["turn"],
                card["turn"],
            ):
                counts["saved_port_cards"] += trade["cards_saved"]
        counts["settle_final_vp"] += min(10, settle["points"][seat])
        counts["card_final_vp"] += min(10, card["points"][seat])
    return {
        "board": board,
        "field": root["field"],
        "seat": seat,
        "turn": turn,
        "target": target,
        "points": v.own_victory_points,
        "hand": list(v.hand),
        "own_development": list(v.development),
        "rivals_public_points": [p.victory_points for p in v.players if p.player_id != seat],
        "prior_target": root["previous_target"],
        "funded": root["funded_choice"],
        "price": quote,
        "safety_card": bool(root["forecast"]["accept"]),
        "pairs": len(trials),
        "counts": {**counts, "saved_port_cards": counts["saved_port_cards"]},
        "site_fates": fates,
        "earned_resources": [earned[r] for r in RESOURCES],
        "by_draw": faces,
        "card_effect": (counts["card_wins"] - counts["settle_wins"]) / len(trials),
    }


def interval(arr):
    return np.quantile(arr, [0.025, 0.975]).tolist()


def boot(values, rng):
    return rng.choice(values, (20000, len(values))).mean(axis=1)


def group(data, rng):
    if not data:
        return {"boards": 0, "pairs": 0}
    totals, face_counts = Counter(), {}
    for r in data:
        totals.update(r["counts"])
        for face, rec in r["by_draw"].items():
            face_counts.setdefault(face, Counter()).update(rec)
    n = sum(r["pairs"] for r in data)
    eff = [r["card_effect"] for r in data]
    assert (
        totals["card_only_wins"] - totals["settle_only_wins"]
        == totals["card_wins"] - totals["settle_wins"]
    )
    return {
        "boards": len(data),
        "pairs": n,
        **totals,
        "card_effect_pp": 100 * mean(eff),
        "root_ci95_pp": interval(100 * boot(eff, rng)),
        "positive_tied_negative_roots": [
            sum(np.sign(e) == s for e in eff).item() for s in (1, 0, -1)
        ],
        "predicted_income": mean(sum(r["price"]["lost_site_income"]) for r in data),
        "observed_income": mean(sum(r["earned_resources"]) / r["pairs"] for r in data),
        "predicted_recovery": mean(r["price"]["recovery_by_two"] for r in data),
        "observed_recovery": mean(r["counts"]["recovered_by_two"] / r["pairs"] for r in data),
        "by_draw": face_counts,
    }


def estimate_weighted(rows, forked):
    # Use known cell sizes and mean differences within each sampled cell.
    samples, cells = [], []
    for field in FIELDS:
        for buy in (False, True):
            population = [r for r in rows if r["field"] == field and r["price"]["buy_card"] == buy]
            sampled = [r for r in forked if r["field"] == field and r["price"]["buy_card"] == buy]
            if not population:
                continue
            assert sampled
            cell_weight = len(population) / len(rows)
            for r in sampled:
                samples.append((cell_weight / len(sampled), r))
            cells.append(
                {
                    "field": field,
                    "pricer_buys": buy,
                    "eligible": len(population),
                    "sampled": len(sampled),
                    "inclusion": len(sampled) / len(population),
                }
            )
    assert abs(sum(w for w, _ in samples) - 1) < 1e-10
    measures = {
        "always_card_minus_stock_pp": lambda r: 100 * r["card_effect"],
        "priced_minus_safety_pp": lambda r: (
            100 * r["card_effect"] * (int(r["price"]["buy_card"]) - int(r["safety_card"]))
        ),
        "predicted_income": lambda r: sum(r["price"]["lost_site_income"]),
        "observed_income": lambda r: sum(r["earned_resources"]) / r["pairs"],
        "predicted_recovery": lambda r: r["price"]["recovery_by_two"],
        "observed_recovery": lambda r: r["counts"]["recovered_by_two"] / r["pairs"],
    }
    estimates = {k: sum(w * fn(r) for w, r in samples) for k, fn in measures.items()}
    # Forecasts are available for the full eligibility census.
    estimates["predicted_income"] = mean(sum(r["price"]["lost_site_income"]) for r in rows)
    estimates["predicted_recovery"] = mean(r["price"]["recovery_by_two"] for r in rows)
    return {"sampling_cells": cells, **estimates}


def policy_difference(rows, changes, rng):
    mean_total = 0.0
    draws = np.zeros(20000)
    for field in FIELDS:
        field_rows = [r for r in rows if r["field"] == field]
        if field_rows:
            delta = [changes.get(r["board"], 0.0) for r in field_rows]
            weight = len(field_rows) / len(rows)
            mean_total += weight * mean(delta)
            draws += weight * boot(delta, rng)
    return {"boards": len(rows), "delta_pp": 100 * mean_total, "ci95_pp": interval(100 * draws)}


def score():
    freeze = HERE / "freeze.json"
    assert sources() == json.loads(freeze.read_bytes())["sources"]
    rows, screen_sha = read_rows(HERE / "screen.jsonl.gz")
    pairs, pair_sha = read_rows(HERE / "pairs.jsonl.gz")
    selected = selection(rows)
    assert {"screen_sha256": screen_sha, "selected": selected} == json.loads(
        (HERE / "selection.json").read_bytes()
    )
    mapping = {r["board"]: r for r in rows}
    forked = []
    for task, played in zip(selected, pairs, strict=True):
        assert task["board"] == played["board"] and len(played["futures"]) == task["pairs"]
        forked.append(root_outcome(mapping[task["board"]], played["futures"]))
    eligible = [r for r in rows if "price" in r]
    rng = np.random.default_rng(DOMAIN * 1000 + 903)
    buys = [r for r in forked if r["price"]["buy_card"]]
    keeps = [r for r in forked if not r["price"]["buy_card"]]
    assert {r["board"] for r in buys} == {r["board"] for r in eligible if r["price"]["buy_card"]}
    effects = {r["board"]: r["card_effect"] for r in buys}
    groups = {
        k: group(grp, rng)
        for k, grp in (
            ("overrides", buys),
            ("sampled_keeps", keeps),
            *(
                (f + "_" + g, [r for r in arr if r["field"] == f])
                for f in FIELDS
                for g, arr in (("overrides", buys), ("sampled_keeps", keeps))
            ),
        )
    }
    contrast = {}
    if buys and keeps:
        # Controls were drawn separately in each field. Weight by actual control counts.
        field_effect, field_draws = 0.0, np.zeros(20000)
        ct = len(eligible) - len(buys)
        for f in FIELDS:
            keep_values = [r["card_effect"] for r in keeps if r["field"] == f]
            weight = sum(r["field"] == f and not r["price"]["buy_card"] for r in eligible) / ct
            if weight:
                field_effect += weight * mean(keep_values)
                field_draws += weight * boot(keep_values, rng)
        values = [r["card_effect"] for r in buys]
        contrast = {
            "effect_difference_pp": 100 * (mean(values) - field_effect),
            "root_ci95_pp": interval(100 * (boot(values, rng) - field_draws)),
        }
    examples = {}
    for label, targets, sign in (
        ("override_gain", buys, 1),
        ("override_loss", buys, -1),
        ("missed_card_gain", keeps, 1),
        ("correct_settle", keeps, -1),
    ):
        ex = next((r for r in targets if np.sign(r["card_effect"]) == sign), None)
        if ex:
            examples[label] = ex["board"]
    return {
        "freeze_sha256": sha(freeze.read_bytes()),
        "screen_sha256": screen_sha,
        "pairs_sha256": pair_sha,
        "n_assigned": len(rows),
        "n_eligible": len(eligible),
        "n_card": len(buys),
        "groups": groups,
        "selection_contrast": contrast,
        "all_eligible": estimate_weighted(eligible, forked),
        "priced_minus_stock_eligible": policy_difference(eligible, effects, rng),
        "priced_minus_stock_all_starts": policy_difference(rows, effects, rng),
        "examples": examples,
        "positions": forked,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("write", "verify"))
    args = parser.parse_args()
    summary = score()
    path = Path(__file__).with_name("summary.json")
    if args.phase == "write":
        dump(path, summary)
    else:
        assert summary == json.loads(path.read_bytes())
    print(json.dumps({k: v for k, v in summary.items() if k != "positions"}))
