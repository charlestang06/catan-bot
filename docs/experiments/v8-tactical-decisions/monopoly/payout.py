"""Compare Monopoly declarations on public-compatible hands and funded purchases."""

import math
import runpy
from collections import Counter
from dataclasses import replace
from pathlib import Path
from random import Random

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import _context_supported, _PublicContract
from colonist_rl.planner.race_to_ten import _PublicRace

HERE = Path(__file__).resolve().parent
FINISH = HERE.parents[1] / "v8-routes-to-ten/finish"
PROOFS = runpy.run_path(str(FINISH / "cards.py"))
MONO = "PLAY_MONOPOLY"
WORLDS = 24
STANDARD = RulesConfig.standard()


def samples(view, initial):
    """Sample joint rival holdings by public moments, bounds, totals and bank evidence."""
    bank = PROOFS["public_bank"](view, initial, view.legal_actions)
    supply = view.rules.bank_resources
    outside = tuple(s - h for s, h in zip(supply, view.hand, strict=True))
    if bank.bank_lower == bank.bank_upper:
        return [(tuple(n - b for n, b in zip(outside, bank.bank_lower)), bank.bank_lower)] * WORLDS
    beliefs = {b.player_id: b for b in view.beliefs}
    hands = []
    for rival in view.players:
        if rival.player_id == view.player_id:
            continue
        possible = possible_trade_hands(view, rival.player_id)
        if not possible:
            return []
        belief = beliefs.get(rival.player_id)
        logweights = [
            -0.5
            * sum(
                (x - mean) ** 2 / (variance + 0.5)
                for x, mean, variance in zip(h, belief.expected, belief.variance, strict=True)
            )
            if belief
            else 0.0
            for h in possible
        ]
        max_log = max(logweights)
        weights = [math.exp(v - max_log) for v in logweights]
        hands.append((possible, weights))
    rng = Random(811314)
    worlds = []
    for _ in range(32 * WORLDS):
        holdings = [rng.choices(h, weights=w)[0] for h, w in hands]
        haul = tuple(map(sum, zip(*holdings, strict=True)))
        inventory = tuple(n - x for n, x in zip(outside, haul, strict=True))
        if all(lo <= n <= hi for lo, n, hi in zip(bank.bank_lower, inventory, bank.bank_upper)):
            worlds.append((haul, inventory))
            if len(worlds) == WORLDS:
                return worlds
    return []


def four_rolls():
    rng = Random(811315)
    return tuple(
        tuple(rng.randint(1, 6) + rng.randint(1, 6) for _ in range(4)) for _ in range(WORLDS)
    )


ROLLS = four_rolls()


def value(race, worlds, resource):
    totals = Counter()
    receipts = Counter()
    routes = Counter()
    for (haul, inventory), rolls in zip(worlds, ROLLS, strict=True):
        hand = list(race.initial.hand)
        receipt = 0 if resource is None else haul[resource]
        if resource is not None:
            hand[resource] += receipt
        state = replace(race.initial, hand=tuple(hand), bank_lower=inventory, bank_upper=inventory)
        now, holder, steps = race._turn(state, race.holder, frozenset())
        points = race.points(now, holder)
        receipts[receipt] += 1
        routes[tuple((s.kind, s.target, s.give, s.receive) for s in steps)] += 1
        totals["score_now"] += points - race.view.own_victory_points
        totals["win_now"] += points >= race.target
        totals["trade_now"] += any(s.kind == "MARITIME_TRADE" for s in steps)
        if points < race.target:
            next_state = race._roll(now, rolls)
            end, end_holder, _ = race._turn(next_state, holder, frozenset())
        else:
            end, end_holder = now, holder
        future_points = race.points(end, end_holder)
        totals["score_next"] += future_points - points
        totals["win_next"] += future_points >= race.target > points
        # Added production per physical roll, holding the robber fixed.
        for building in end.buildings:
            if building.owner == race.actor:
                totals["income"] += (
                    building.level
                    * sum(6 - abs(7 - roll) for roll, _ in race.yields[building.vertex])
                    / 36
                )
    mean = {k: v / WORLDS for k, v in totals.items()}
    utility = sum(
        mean[k] * weight
        for k, weight in (
            ("score_now", 1),
            ("win_now", 5),
            ("score_next", 0.52),
            ("win_next", 2),
            ("income", 0.70),
        )
    )
    mode = routes.most_common(1)[0][0]
    return {
        "value": round(utility, 6),
        "outcomes": {k: round(v, 6) for k, v in mean.items()},
        "payouts": sorted(receipts.items()),
        "mean_haul": sum(n * c for n, c in receipts.items()) / WORLDS,
        "most_frequent_now": [
            {"kind": k, "target": t, "give": g, "receive": r} for k, t, g, r in mode
        ],
        "mode_worlds": routes[mode],
    }


def menu(view):
    if not (
        view.rules == STANDARD
        and 4 <= view.own_victory_points <= 9
        and not view.context.has_played_development_card
        and _context_supported(view)
    ):
        return ()
    return tuple(a for a in view.legal_actions if a.kind == MONO)


def evaluate(view, stock, policy, diagnostic=False):
    cards = menu(view)
    if not cards:
        return stock, None
    reason = "eligible"
    if stock.kind not in (MONO, "END_TURN"):
        reason = "other_stock_action"
    elif PROOFS["already_winning"](view, stock, policy._finisher):
        reason = "protected"
    elif view.own_victory_points >= 6:
        plays = PROOFS["card_choices"](view)
        if PROOFS["prior_proof"](view, stock) or PROOFS["enhanced"](view, plays, stock):
            reason = "protected"
    if not diagnostic and reason != "eligible":
        return stock, {"reason": reason}
    try:
        race = _PublicRace(view)
        worlds = samples(view, race.initial)
    except _PublicContract:
        worlds = []
    if not worlds:
        return stock, {"reason": "inconsistent_public_worlds"}
    estimates = {a.resource: value(race, worlds, RESOURCES.index(a.resource)) for a in cards}
    hold = value(race, worlds, None)
    best = max(cards, key=lambda a: (estimates[a.resource]["value"], a == stock))
    old_value = hold["value"] + 0.65 if stock.kind != MONO else estimates[stock.resource]["value"]
    delta = estimates[best.resource]["value"] - old_value
    selected = best if reason == "eligible" and best != stock and delta >= 0.12 else stock
    return selected, {
        "reason": reason,
        "points": view.own_victory_points,
        "hand": view.hand,
        "best_declaration": best.resource,
        "stock": [stock.kind, stock.resource],
        "selected": [selected.kind, selected.resource],
        "advantage": round(delta, 6),
        "hold": hold,
        "options": estimates,
    }


class PayoutPlanner(PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.counts = Counter()
        self.turns = set()
        self.root = None
        self.observed = None

    def act(self, view):
        stock = super().act(view)
        # Observe the proceeds before any further choice, never during forecasting.
        if (
            self.root
            and self.observed is None
            and view.context.kind == "PLAY_TURN"
            and view.context.turn_number == self.root["turn"]
        ):
            delta = [a - b for a, b in zip(view.hand, self.root["hand"], strict=True)]
            idx = RESOURCES.index(self.root["selected"][1])
            if view.context.version == self.root["version"] + 1:
                assert all(n == 0 for i, n in enumerate(delta) if i != idx) and delta[idx] >= 0
                self.observed = delta[idx]
        if self.root or not menu(view):
            return stock
        self.turns.add(view.context.turn_number)
        move, details = evaluate(view, stock, self)
        self.counts[details["reason"]] += 1
        if move != stock:
            self.root = {
                **details,
                "turn": view.context.turn_number,
                "version": view.context.version,
            }
        return move
