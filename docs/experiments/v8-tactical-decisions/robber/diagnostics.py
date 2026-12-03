"""Compare public forecasts at the two prior mistakes with their complete native continuations."""

import argparse
import json
from collections import Counter
from random import Random
from unittest.mock import patch

import experiment
import numpy as np
from experiment import ARENA, ARMS, HERE, PREVIOUS, Monitor, game, paired, read_rows
from model import _port_ratios, affordable, card_worlds, resource_worlds
from steal import DRAW_COST, ROAD_COST, hand_weights, stock_cards

from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES


def archive():
    one = next(
        r
        for r in json.loads((PREVIOUS / "known-cases.json").read_bytes())
        if r["board"] == 811210084
    )
    two = next(r for r in read_rows(PREVIOUS / "screen-games.jsonl.gz") if r["board"] == 811270034)
    return one, two


def native(slot, root, *, displaced):
    rival = (slot["seat"] + 1) % 4
    observed = []
    run = ARENA["run_game"]
    original = run.__globals__["ChanceTape"]

    class Inspect(original):
        def step(self, driver, view, action):
            env = driver.env
            watch = (
                view.context.version >= root["version"]
                and view.context.turn_number <= root["turn"] + 1
            )
            if watch:
                before = np.array([env._hand(s) for s in range(4)], int)
                ps = env.game.state.player_state
                cards = [ps[f"P{rival}_{c}_IN_HAND"] for c in DEVELOPMENT_CARDS]
                bank = np.array(view.rules.bank_resources) - before.sum(0)
                ratio = np.array(_port_ratios(view, rival))
                legal = (
                    sorted({a.kind for a in view.legal_actions}) if view.player_id == rival else []
                )
            result = super().step(driver, view, action)
            if watch:
                after = np.array([env._hand(s) for s in range(4)], int)
                gain = after[slot["seat"]] - before[slot["seat"]]
                observed.append(
                    {
                        "version": view.context.version,
                        "turn": view.context.turn_number,
                        "seat": view.player_id,
                        "action": action.kind,
                        "target": action.target,
                        "partner": action.partner,
                        "hand_before": before[rival].tolist(),
                        "hand_after": after[rival].tolist(),
                        "stolen": RESOURCES[int(gain.argmax())]
                        if action.kind == "MOVE_ROBBER" and gain.max() == 1
                        else None,
                        "true_held_card_faces": cards,
                        "visible_points": view.players[rival].victory_points,
                        "could_fund_development": bool(
                            affordable(before[rival, None, :], bank[None, :], DRAW_COST, ratio)[0]
                        ),
                        "buy_development_legal": "BUY_DEVELOPMENT_CARD" in legal,
                        "roll": int(self.rolls[-1][1]) if action.kind == "ROLL" else None,
                        "bank_before": bank.tolist(),
                        "port_ratio": ratio.tolist(),
                    }
                )
            return result

    with patch.dict(run.__globals__, {"ChanceTape": Inspect}):
        raw, _ = game(slot, Monitor((), replay=root if displaced else None))
    return raw, observed


def ceiling(row, menu):
    """Fix the realized native pre-build state; vary only the missing theft card."""
    victim = (row["seat"] + 1) % 4
    first = menu[0]
    after_roll = next(
        i for i, e in enumerate(menu) if e["action"] == "ROLL" and e["seat"] == victim
    )
    # First native own decision after production, including any immediately playable old card.
    future = next(e for e in menu[after_roll + 1 :] if e["seat"] == victim)
    orig = np.array(first["hand_before"])
    hand = np.array(future["hand_before"])
    bank = np.array(future["bank_before"])
    # Counterfactual focal receipt replaces the actual receipt; global bank supply is unchanged.
    if first["partner"] == victim and first["stolen"]:
        hand[RESOURCES.index(first["stolen"])] += 1
    ratio = np.array(future["port_ratio"])
    cost = DRAW_COST if row["board"] == 811210084 else 2 * ROAD_COST
    free = 0 if row["board"] == 811210084 else 2
    cash = lambda held: bool(affordable(held[None, :], bank[None, :], cost, ratio, free)[0])
    resources = []
    for idx, count in enumerate(orig):
        if not count:
            continue
        alternate = hand.copy()
        alternate[idx] -= 1
        assert (alternate >= 0).all()
        resources.append(
            {
                "stolen": RESOURCES[idx],
                "prior_chance": count / int(orig.sum()),
                "economic_line_funded": cash(alternate),
            }
        )
    return {
        "fixed_native_post_roll_hand_without_steal": hand.tolist(),
        "without_theft_from_next": cash(hand),
        "after_stealing_from_next": sum(
            r["prior_chance"] * r["economic_line_funded"] for r in resources
        ),
        "by_resource": resources,
        "rival": victim,
        "price": cost.tolist(),
        "plenty_allowed": bool(free),
    }


def public_probe(slot, root):
    samples = []

    def inspect_samples(view, actions):
        rng = Random(81132071 + 193 * view.context.version + 17 * view.context.turn_number)
        hands = resource_worlds(view, rng)
        held, _ = card_worlds(view, rng)
        rival = (slot["seat"] + 1) % 4
        weights = hand_weights(view, hands)["belief"]
        left = stock_cards(view, held)
        samples.append(
            {
                "rival": rival,
                "rival_possible_resource_vectors": sorted(
                    {tuple(int(n) for n in hand) for hand in hands[:, rival]}
                ),
                "rival_sampled_hidden_points": dict(
                    sorted(Counter(map(int, held[:, rival, 4])).items())
                ),
                "remaining_deck_size": sorted(set(map(int, left.sum(axis=1)))),
                "undealt_victory_points_histogram": dict(
                    sorted(Counter(map(int, left[:, 4])).items())
                ),
                "belief_effective_worlds": float(1 / (weights @ weights)),
            }
        )
        return original(view, actions)

    original = experiment.forecast
    with patch.object(experiment, "forecast", inspect_samples):
        current = paired((slot, ARMS, root["version"]))
    assert len(samples) == 1
    return current, samples[0]


def anchors():
    result = []
    for row in archive():
        root = row["arms"]["cards"]["root"]
        slot = {k: row[k] for k in ("board", "chance", "seat", "field", "layout")}
        current, sampled = public_probe(slot, root)
        native_cases = {}
        for tag, changed in (("stock", False), ("previous_steal", True)):
            raw, steps = native(slot, root, displaced=changed)
            assert raw["trace"] == (row["arms"]["cards"] if changed else row["stock"])["trace"]
            native_cases[tag] = {
                "winner": raw["winner"],
                "turn": raw["turn"],
                "trace": raw["trace"],
                "native_steps": steps,
                "resource_ceiling": ceiling(row, steps),
            }
        assert current["stock"]["trace"] == row["stock"]["trace"]
        result.append(
            {
                "panel": current,
                "sampled_root": sampled,
                "previous_choice": root["selected"]["decision"],
                "actual": native_cases,
            }
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    args = parser.parse_args()
    data = anchors()
    path = HERE / "anchor-cases.json"
    if args.mode == "run":
        ARENA["dump"](path, data)
    else:
        assert ARENA["encode"](data) == ARENA["encode"](json.loads(path.read_bytes()))
    for r in data:
        print(r["panel"]["board"], {k: v["resource_ceiling"] for k, v in r["actual"].items()})
