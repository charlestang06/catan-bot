"""Validate current next-seat buying power using hidden state only to construct the label."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from random import Random
from unittest.mock import patch

import numpy as np
from experiment import ARENA, ARMS, HERE, Monitor, game, read_rows
from model import _port_ratios, affordable, identity, resource_worlds
from steal import DRAW_COST, hand_weights, thefts

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def before(view, action):
    rng = Random(81132071 + 193 * view.context.version + 17 * view.context.turn_number)
    hands = resource_worlds(view, rng)
    if hands is None:
        return None
    after, w, mass = thefts(hands, action, view.player_id)
    weights = hand_weights(view, hands)
    next_seat = (view.player_id + 1) % 4
    ratio = np.array(_port_ratios(view, next_seat))
    pay = affordable(
        after[:, next_seat],
        np.array(view.rules.bank_resources) - after.sum(axis=1),
        DRAW_COST,
        ratio,
    )
    return {k: float((mass * weights[k][w]) @ pay) for k in ARMS}


def observe(slot):
    run = ARENA["run_game"]
    original = run.__globals__["ChanceTape"]
    stored = []

    class BuyerLabel(original):
        def step(self, driver, view, action):
            # Only the stock actor acts. All predictors are computed before the native step.
            eligible = (
                not stored
                and view.player_id == slot["seat"]
                and action.kind == "MOVE_ROBBER"
                and len(view.legal_actions) > 1
                and max(p.victory_points for p in view.players if p.player_id != view.player_id)
                >= 7
            )
            if eligible:
                predictions = before(view, action)
            result = super().step(driver, view, action)
            if eligible:
                seat = (view.player_id + 1) % 4
                hands = np.array([driver.env._hand(s) for s in range(4)])
                bank = np.array(view.rules.bank_resources) - hands.sum(axis=0)
                ratio = np.array(_port_ratios(view, seat))
                can = bool(affordable(hands[None, seat, :], bank[None, :], DRAW_COST, ratio)[0])
                stored.append(
                    {
                        "version": view.context.version,
                        "turn": view.context.turn_number,
                        "next_seat": seat,
                        "next_points": view.players[seat].victory_points,
                        "stock_choice": identity(action),
                        "predictions": predictions,
                        "funded_after_native_steal": can,
                    }
                )
            return result

    with patch.dict(run.__globals__, {"ChanceTape": BuyerLabel}):
        r, _ = game(slot, Monitor(()))
    return {**slot, "trace": r["trace"], "observation": stored[0] if stored else None}


def summarize(rows):
    eligible = [
        r["observation"] for r in rows if r["observation"] and r["observation"]["predictions"]
    ]
    out = {}
    for tag, s in (
        ("all", eligible),
        ("next_seat_shows_seven", [r for r in eligible if r["next_points"] >= 7]),
        (
            "next_seat_robbed",
            [r for r in eligible if r["next_seat"] == r["stock_choice"]["partner"]],
        ),
    ):
        if not s:
            out[tag] = {"boards": 0}
            continue
        label = np.array([r["funded_after_native_steal"] for r in s], int)
        preds = np.array([[r["predictions"][k] for r in s] for k in ARMS])
        errors = (preds - label) ** 2
        rng = np.random.default_rng(811323)
        diff = rng.choice(errors[1] - errors[0], size=(16000, len(s))).mean(1)
        out[tag] = {
            "boards": len(s),
            "funded": int(label.sum()),
            "observed": float(label.mean()),
            "mean_forecasts": dict(zip(ARMS, preds.mean(1).tolist(), strict=True)),
            "brier": dict(zip(ARMS, errors.mean(1).tolist(), strict=True)),
            "belief_minus_uniform_brier_ci95": np.quantile(diff, [0.025, 0.975]).tolist(),
        }
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", default=3, type=int)
    args = p.parse_args()
    slots = json.loads((HERE / "freeze.json").read_bytes())["stages"]["screen"]
    path = HERE / "buying-power.json"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            data = []
            for i, r in enumerate(pool.map(observe, slots), 1):
                data.append(r)
                if i % 16 == 0:
                    print(i, "of", len(slots), flush=True)
    else:
        data = json.loads(path.read_bytes())["positions"]
    journal_path = HERE / "screen-games.jsonl.gz"
    if journal_path.exists() or args.mode != "run":
        journal = read_rows(HERE / "screen-games.jsonl.gz")
        assert all(
            r["trace"] == q["stock"]["trace"] and r["board"] == q["board"]
            for r, q in zip(data, journal, strict=True)
        )
    out = {
        "positions": data,
        "groups": summarize(data),
        "protocol_sha256": ARENA["sha"]((HERE / "AFFORDABILITY.md").read_bytes()),
    }
    if args.mode == "run":
        ARENA["dump"](path, out)
    else:
        assert ARENA["encode"](out) == ARENA["encode"](json.loads(path.read_bytes()))
    if args.mode == "replay":
        i = next(i for i, r in enumerate(data) if r["observation"])
        assert ARENA["encode"](data[i]) == ARENA["encode"](observe(slots[i]))
    print(out["groups"], flush=True)
