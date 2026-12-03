"""Value the next affordable build for each guarded fallback trade of frozen planner v5."""
from __future__ import annotations

import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

STUDY = Path(__file__).resolve().parent
TRADE = STUDY.parent / "trade-scorer-replay"
sys.path.append(str(TRADE))
sys.path.append(str(TRADE / "price-ablation"))

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import DEVELOPMENT_CARDS
from colonist_rl.incoming_trade_risk import hand_after_trade, point_build_options
from colonist_rl.planner.goal_trade import _readiness
from colonist_rl.planner.destination_roads import _ports
from colonist_rl.planner.opening_portfolios import _owned_pips, _port_ratios
from colonist_rl.planner.public_turn_planner import _WEIGHTS
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances
from colonist_rl.strategy_controller import _vertex_pips
from learned_trade import FEATURES, HumanChoiceRanker, LearnedFallbackPolicy, is_affordable, spend_options
from ranking import safe_menu

KINDS = ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD")
ROAD, SETTLEMENT, CITY, DEV = (PUBLIC_BUILD_COSTS[k] for k in KINDS)
ROAD_SETTLEMENT = tuple(r + s for r, s in zip(ROAD, SETTLEMENT, strict=True))


@lru_cache(maxsize=1)
def learned_weights():
    return np.asarray(HumanChoiceRanker.load().weights)


def fraction_funded(hand, cost):
    return sum(min(n, needed) for n, needed in zip(hand, cost, strict=True)) / sum(cost)


@dataclass
class BuildValues:
    """Approximate values in units of one victory point, at a single observed board."""

    options: dict
    point_goals: tuple
    direct_payoff: float
    expansion_payoff: float
    city_payoff: float
    dev_payoff: float
    road_points: int

    @classmethod
    def from_view(cls, view):
        options = spend_options(view)
        actor = view.player_id
        player = next(p for p in view.players if p.player_id == actor)
        raw_pips = _vertex_pips(view, suppress_robber=True)
        own_pips = _owned_pips(view, raw_pips, actor)
        ratios = _port_ratios(view, actor)
        # The v5 projected-turn objective weights points by 100 and production by 20.
        def site_value(vertex, *, settlement):
            weighted_pips = sum(p * w for p, w in zip(raw_pips[vertex], _WEIGHTS, strict=True))
            # Port gains are expected extra cards per 36 rolls, in the planner's public heuristic.
            extra_cards = _ports(view, vertex, own_pips, raw_pips[vertex], ratios) if settlement else 0.0
            return 1 + 0.20 * (weighted_pips + extra_cards) / 36

        distances = settlement_site_distances(view, actor, settlement_exclusion(view.board, view.buildings))
        direct = max((site_value(v, settlement=True) for v, dist in distances.items() if dist == 0),
                     default=0.0)
        expansion = max((site_value(v, settlement=True) for v, dist in distances.items()
                         if dist == 1 and sum(raw_pips[v]) > 0), default=0.0)
        city = max((site_value(b.vertex, settlement=False) for b in view.buildings
                    if b.owner == actor and b.level == 1), default=0.0)
        points = dict(point_build_options(view, actor))
        deck = dict(zip(DEVELOPMENT_CARDS, view.rules.development_cards, strict=True))
        dev = deck["VICTORY_POINT"] / sum(deck.values())
        if not player.has_largest_army:
            target = max(3, 1 + max(p.played_knights for p in view.players if p.player_id != actor))
            knights_needed = max(1, target - player.played_knights)
            dev += (deck["KNIGHT"] / sum(deck.values())) * 2 / knights_needed
        goals = []
        if KINDS[2] in options:
            goals.append((CITY, 1.3))
        if direct:
            goals.append((SETTLEMENT, 1.2))
        elif expansion:
            goals.append((ROAD_SETTLEMENT, 1.2))
        return cls(options, tuple(goals), max(direct, points.get(SETTLEMENT, 0)), expansion,
                   city, dev, points.get(ROAD, 0))

    def reserve(self, hand):
        # Same readiness and retained-card coefficients as the incumbent domestic price selector.
        return (0.15 * _readiness(hand, self.point_goals) if self.point_goals else 0) + 0.04 * sum(hand)

    def for_hand(self, hand):
        """Best public target per affordable class plus remaining point-recipe reserve."""
        keep = self.reserve(hand)
        values = []
        for kind, payoff in zip(KINDS, (0, self.direct_payoff, self.city_payoff, self.dev_payoff),
                                strict=True):
            cost = self.options.get(kind)
            if cost is None or not is_affordable(hand, cost):
                values.append(keep)
                continue
            left = tuple(n - c for n, c in zip(hand, cost, strict=True))
            if kind == "BUILD_ROAD":
                # Credit half of a one-road settlement's value, further discounted
                # by cards retained for the follow-up. Existing direct sites already
                # provide this opportunity. A road can alternatively take the award.
                site_gain = max(0.0, self.expansion_payoff - self.direct_payoff)
                payoff = max(self.road_points, 0.5 * site_gain * fraction_funded(left, SETTLEMENT))
            values.append(payoff + self.reserve(left))
        return np.asarray([*values, keep])


def _scores(view, mode, tracker):
    from forecast import forecast_probabilities

    mode = "history" if mode == "full" else mode
    if mode not in {"learned", "prior", "terms", "history"}:
        raise ValueError(f"unknown trade ranker {mode}")
    offers, x = safe_menu(view)
    if not offers:
        return [], None, None, {}
    weights = learned_weights()
    learned = x @ weights
    if mode == "learned":
        return offers, learned, learned, {}

    terms = list(dict.fromkeys((offer.give, offer.receive) for offer in offers))
    probabilities = forecast_probabilities(view, terms, mode, tracker=tracker)
    if probabilities.shape != (len(terms), 5):
        raise ValueError("unexpected spending forecast shape")
    value = BuildValues.from_view(view)
    before = value.for_hand(view.hand)
    detail = {}
    for price, probs in zip(terms, probabilities, strict=True):
        after_hand = hand_after_trade(view.hand, *price)
        delta = value.for_hand(after_hand) - before
        detail[price] = (float(probs @ delta), probs, delta)
    # One point of predicted use receives the original fitted logit weight
    # for a newly enabled point build. All partners at a price share the addition.
    scale = weights[FEATURES.index("new_point_build")]
    additions = np.array([detail[offer.give, offer.receive][0] for offer in offers])
    return offers, learned + scale * additions, learned, detail


def ranked_offers(view, mode, *, tracker=None, diagnostics=True):
    """Exact safe fallback menu sorted stably. Rows with details for replay audits."""
    offers, scores, learned, detail = _scores(view, mode, tracker)
    if not offers:
        return []
    rows = []
    for i in np.argsort(-scores, kind="stable"):
        offer = offers[i]
        gain, probs, values = detail.get((offer.give, offer.receive), (0.0, (), ()))
        row = {"offer": offer, "score": float(scores[i]), "learned_logit": float(learned[i]),
               "payoff": gain}
        if diagnostics:
            row.update(probabilities=list(map(float, probs)), values=list(map(float, values)))
        rows.append(row)
    return rows


class ForecastRanker:
    def __init__(self, mode, tracker):
        self.mode = mode
        self.tracker = tracker

    def fallback(self, view):
        offers, scores, _, _ = _scores(view, self.mode, self.tracker)
        return offers[int(np.argmax(scores))] if offers else None


def make_policy(mode="history"):
    from forecast import PublicPrefixTracker

    tracker = PublicPrefixTracker()
    ranker = HumanChoiceRanker.load() if mode == "learned" else ForecastRanker(mode, tracker)
    policy = LearnedFallbackPolicy(ranker)
    policy.forecast_tracker = tracker
    return policy
