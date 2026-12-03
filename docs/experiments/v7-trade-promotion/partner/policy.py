"""Pick a recipient for an existing learned price using their modeled acceptance."""

from dataclasses import replace
from functools import cache
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner, _recipient_can_trade
from colonist_rl.trades import validate_trade_offer


HERE = Path(__file__).resolve().parent
FEATURES = (
    "expected_card",
    "payer_share",
    "nonworsening_payer_share",
    "recipe_value_change",
    "offered_scarcity",
    "stock",
    "public_points",
)
CANDIDATE_FILES = ("coefficients.json",)
REFERENCE_GOALS = HeuristicPolicy(0)


def features(view, offer):
    who = offer.recipient
    p = next(x for x in view.players if x.player_id == who)
    belief = next((b for b in view.beliefs if b.player_id == who), None)
    availability = np.clip(belief.expected if belief else (p.resource_count / 5,) * 5, 0, 1)
    requested = offer.receive.index(1)
    offered_scarcity = np.dot(offer.give, 1 - availability) / sum(offer.give)
    hands = np.asarray(possible_trade_hands(view, who), dtype=int).reshape(-1, 5)
    can_pay = np.all(hands >= offer.receive, axis=1)
    payers = hands[can_pay]
    chance = favourable = delta = 0.0
    if len(payers):
        public = SimpleNamespace(player_id=who, players=view.players, buildings=view.buildings)
        goals = REFERENCE_GOALS._goals(public)

        def value(cards):
            fraction = [
                weight * np.minimum(cards, cost).sum(axis=1) / sum(cost) for cost, weight in goals
            ]
            return np.max(fraction, axis=0) + 0.025 * np.minimum(cards, 4).sum(axis=1)

        gain = value(payers - offer.receive + offer.give) - value(payers)
        chance = float(can_pay.mean())
        favourable = np.count_nonzero(gain >= 0) / len(hands)
        delta = float(gain.mean())
    return tuple(
        map(
            float,
            (
                availability[requested],
                chance,
                favourable,
                delta,
                offered_scarcity,
                p.resource_count / 8,
                p.victory_points / view.rules.victory_points,
            ),
        )
    )


def candidates(view, original):
    clockwise = sorted(
        view.context.eligible_partners, key=lambda p: (p - view.player_id) % len(view.players)
    )
    result = []
    for who in clockwise:
        proposed = original if who == original.recipient else replace(original, recipient=who)
        if validate_trade_offer(proposed, view, view.context) and (
            who == original.recipient or _recipient_can_trade(view, proposed)
        ):
            result.append(proposed)
    assert any(o == original for o in result)
    return result


@cache
def model():
    data = json.loads((HERE / "coefficients.json").read_bytes())
    assert tuple(data["features"]) == FEATURES
    return data


def probabilities(rows, coefficient):
    x = (np.asarray(rows) - coefficient["center"]) / coefficient["scale"]
    logits = np.clip(x @ coefficient["slope"] + coefficient["intercept"], -40, 40)
    return 1 / (1 + np.exp(-logits))


def select(original_index, probabilities):
    best = int(np.argmax(probabilities))
    return best if probabilities[best] - probabilities[original_index] >= 0.10 else original_index


class PartnerPlanner(LearnedTradePlanner):
    trade_identity = "protected-pricing+learned-terms+recipient-logistic-v1"

    def propose(self, view):
        original = super().propose(view)
        if original is None or not original.offer_id.startswith("choice-"):
            return original
        choices = candidates(view, original)
        if len(choices) == 1:
            return original
        scores = probabilities([features(view, o) for o in choices], model())
        return choices[select(choices.index(original), scores)]
