"""Validate the public probability of breaking a development purchase on stock games."""

import argparse
import gzip
import hashlib
import inspect
import json
import runpy
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner.opening_portfolios import _port_ratios
from colonist_rl.planner.race_to_ten import _PublicRace
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
PANEL = runpy.run_path(str(STUDY.parent / "v8-strategic-continuations/panel.py"))
ARENA = PANEL["ARENA"]
DEFENSE = runpy.run_path(str(STUDY / "robber/steal.py"))
MONOPOLY = runpy.run_path(str(STUDY / "monopoly/payout.py"))
COST = np.array(PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
JOURNAL = HERE / "boards.jsonl.gz"


def fraction_after_each_theft(worlds, seat, supply, ratio):
    hand = worlds[:, seat]
    bank = supply - worlds.sum(axis=1)
    can_pay = DEFENSE["affordable"](hand, bank, COST, ratio)
    weights = hand / hand.sum(axis=1, keepdims=True)
    broken = []
    for idx in range(5):
        reduced = hand.copy()
        reduced[:, idx] -= 1
        after = DEFENSE["affordable"](reduced, bank, COST, ratio)
        broken.append(can_pay & ~after)
    return can_pay.astype(float), weights, np.array(broken).T


def public_thefts(view, seats):
    rng = Random(811330 + 43 * view.context.version + view.player_id)
    worlds = DEFENSE["resource_worlds"](view, rng)
    if worlds is None:
        return None
    priors = DEFENSE["hand_weights"](view, worlds)
    coin = np.array([rng.random() for _ in worlds])
    result = {}
    for seat in sorted(seats):
        before, probabilities, broken = fraction_after_each_theft(
            worlds, seat, np.array(view.rules.bank_resources), _port_ratios(view, seat)
        )
        disruption = (probabilities * broken).sum(axis=1)
        sampled = np.minimum((coin[:, None] >= probabilities.cumsum(axis=1)).sum(axis=1), 4)
        preds = {
            name: {
                "could_pay_before": float(weight @ before),
                "breaks_payment": float(weight @ disruption),
                "can_pay_after": float(weight @ (before - disruption)),
            }
            for name, weight in priors.items()
        }
        preds["one_sample_breaks_payment"] = float(broken[np.arange(len(worlds)), sampled].mean())
        result[seat] = preds
    return result


def actual_thefts(view, hands, seat):
    cards = hands[seat]
    bank = np.asarray(view.rules.bank_resources) - hands.sum(axis=0)
    ratios = _port_ratios(view, seat)

    def can_buy(hand):
        short = [max(0, int(c - h)) for h, c in zip(hand, COST, strict=True)]
        trades = sum(max(0, int(h - c)) // r for h, c, r in zip(hand, COST, ratios, strict=True))
        return all(n <= inventory for n, inventory in zip(short, bank)) and sum(short) <= trades

    before = can_buy(cards)
    lost = 0
    for idx, n in enumerate(cards):
        if n:
            reduced = cards.copy()
            reduced[idx] -= 1
            if before and not can_buy(reduced):
                lost += int(n)
    actual = lost / int(cards.sum())
    vec, probabilities, broken = fraction_after_each_theft(
        hands[None, :, :], seat, np.asarray(view.rules.bank_resources), ratios
    )
    assert bool(before) == bool(vec[0]) and np.isclose(actual, (probabilities * broken).sum())
    return {
        "could_pay_before": bool(before),
        "breaks_payment": actual,
        "can_pay_after": before - actual,
    }


def public_monopoly(view):
    initial = _PublicRace(view).initial
    weighted = MONOPOLY["samples"](view, initial)
    if not weighted:
        return None
    bank = MONOPOLY["PROOFS"]["public_bank"](view, initial, view.legal_actions)
    outside = np.subtract(view.rules.bank_resources, view.hand)
    if bank.bank_lower == bank.bank_upper:
        uniform = np.array([outside - bank.bank_lower])
    else:
        uniform = []
        rng = Random(811333 + view.context.version)
        for _ in range(8):
            worlds = DEFENSE["resource_worlds"](view, rng)
            if worlds is None:
                break
            hauls = worlds.sum(axis=1) - view.hand
            stock = outside - hauls
            fits = ((stock >= bank.bank_lower) & (stock <= bank.bank_upper)).all(axis=1)
            uniform.extend(hauls[fits])
            if len(uniform) >= len(weighted):
                break
        if len(uniform) < len(weighted):
            return None
        uniform = np.array(uniform[: len(weighted)])
    return {
        "uniform": uniform.mean(axis=0).tolist(),
        "weighted": np.mean([haul for haul, _ in weighted], axis=0).tolist(),
        "exact_public_aggregate": bank.bank_lower == bank.bank_upper,
    }


def play(slot):
    records = []
    exclusions = Counter()
    seen = set()

    class Observer(ARENA["ChanceTape"]):
        def step(self, driver, view, move):
            seat = view.player_id
            key = (seat, view.context.turn_number)
            if (
                move.kind == "MOVE_ROBBER"
                and max(p.victory_points for p in view.players if p.player_id != seat) >= 7
            ):
                victims = {
                    a.partner
                    for a in view.legal_actions
                    if a.kind == "MOVE_ROBBER"
                    and a.partner is not None
                    and view.players[a.partner].resource_count
                }
                predictions = public_thefts(view, victims) if victims else {}
                if predictions is None:
                    exclusions["theft_no_public_world"] += 1
                else:
                    for victim, estimates in predictions.items():
                        hands = np.array([driver.env._hand(i) for i in range(4)])
                        belief = next((b for b in view.beliefs if b.player_id == victim), None)
                        records.append(
                            {
                                "kind": "theft",
                                "version": view.context.version,
                                "turn": key[1],
                                "seat": seat,
                                "victim": victim,
                                "uncertain_hand": belief is None or belief.lower != belief.upper,
                                "prediction": estimates,
                                "truth": actual_thefts(view, hands, victim),
                            }
                        )
            if key not in seen and MONOPOLY["menu"](view):
                seen.add(key)
                prediction = public_monopoly(view)
                if prediction is None:
                    exclusions["monopoly_no_public_world"] += 1
                else:
                    hands = np.array([driver.env._hand(i) for i in range(4)])
                    rows = (hands.sum(axis=0) - view.hand).tolist()
                    records.append(
                        {
                            "kind": "monopoly",
                            "version": view.context.version,
                            "turn": key[1],
                            "seat": seat,
                            "prediction": prediction,
                            "truth": rows,
                        }
                    )
            return super().step(driver, view, move)

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    game = ARENA["run_game"]
    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.dict(game.__globals__, {"ChanceTape": Observer}),
    ):
        end, _ = game(slot, "stock")
    return {
        **slot,
        "stock": {k: end[k] for k in ("winner", "points", "turn", "trace")},
        "observations": records,
        "exclusions": dict(exclusions),
    }


def summarize(rows, kind, only_uncertain=False):
    by_board = []
    records = []
    for row in rows:
        group = []
        for r in row["observations"]:
            if r["kind"] != kind:
                continue
            p, t = r["prediction"], r["truth"]
            if kind == "theft":
                if only_uncertain and not r["uncertain_hand"]:
                    continue
                actual = t["breaks_payment"]
                estimates = [
                    0.0,
                    p["one_sample_breaks_payment"],
                    p["uniform"]["breaks_payment"],
                    p["belief"]["breaks_payment"],
                ]
                group.append(np.abs(np.subtract(estimates, actual)))
            else:
                if only_uncertain and p["exact_public_aggregate"]:
                    continue
                group.append([np.abs(np.subtract(p[k], t)).mean() for k in ("uniform", "weighted")])
            records.append(r)
        if group:
            by_board.append(np.mean(group, axis=0))
    if not by_board:
        return {"boards": 0, "positions": 0}
    names = (
        ("no_disruption", "one_sample", "uniform", "weighted")
        if kind == "theft"
        else ("uniform", "weighted")
    )
    values = np.array(by_board)
    diffs = values[:, -1] - values[:, -2]
    boot = np.random.default_rng(811334).choice(diffs, (16000, len(diffs))).mean(axis=1)
    result = {
        "boards": len(values),
        "positions": len(records),
        "board_mean_absolute_errors": dict(zip(names, values.mean(axis=0).tolist(), strict=True)),
        "weighted_minus_uniform_error_95": np.quantile(boot, [0.025, 0.975]).tolist(),
    }
    if kind == "theft":
        result["victim_could_pay_before"] = sum(r["truth"]["could_pay_before"] for r in records)
        result["positive_probability_of_disruption"] = sum(
            r["truth"]["breaks_payment"] > 0 for r in records
        )
    return result


def frozen_sources():
    used = {
        name: hashlib.sha256(inspect.getsource(DEFENSE[name]).encode()).hexdigest()
        for name in ("resource_worlds", "affordable", "hand_weights")
    }
    paths = [
        HERE / "study.py",
        HERE / "PROTOCOL.md",
        STUDY / "monopoly/payout.py",
        STUDY.parent / "v8-routes-to-ten/finish/cards.py",
    ]
    return {
        **used,
        **{p.name + ":" + p.parent.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
        "baseline_gameplay": runpy.run_path(str(STUDY.parent / "v8-routes-to-ten/provenance.py"))[
            "gameplay_digest"
        ](),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["lock", "run", "check", "replay"])
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    lock = HERE / "freeze.json"
    if args.mode == "lock":
        assert not lock.exists()
        ARENA["dump"](
            lock, {"sources": frozen_sources(), "schedule": PANEL["schedule"](811330, 64)}
        )
        return
    plan = json.loads(lock.read_bytes())
    assert plan["sources"] == frozen_sources()
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, row in enumerate(pool.map(play, plan["schedule"]), 1):
                rows.append(row)
                if i % 8 == 0:
                    print(i, "of", len(plan["schedule"]), flush=True)
        JOURNAL.write_bytes(
            gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0)
        )
    raw = gzip.decompress(JOURNAL.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    assert all(
        all(r[k] == v for k, v in s.items()) for r, s in zip(rows, plan["schedule"], strict=True)
    )
    result = {"journal_sha256": hashlib.sha256(raw).hexdigest()}
    result["excluded"] = dict(sum((Counter(r["exclusions"]) for r in rows), Counter()))
    for kind in ("theft", "monopoly"):
        result[kind] = {
            key: summarize(rows, kind, flag) for key, flag in (("all", False), ("uncertain", True))
        }
    if args.mode == "run":
        ARENA["dump"](HERE / "summary.json", result)
    else:
        assert result == json.loads((HERE / "summary.json").read_bytes())
    if args.mode == "replay":
        for kind in ("theft", "monopoly"):
            i = next(
                i for i, r in enumerate(rows) if any(v["kind"] == kind for v in r["observations"])
            )
            assert ARENA["encode"](play(plan["schedule"][i])) == ARENA["encode"](rows[i])
    print(result, flush=True)


if __name__ == "__main__":
    main()
