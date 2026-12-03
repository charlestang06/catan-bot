"""Conditional model for the terms and partner of an explicitly proposed trade."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES, Observation, TradeOffer
from colonist_rl.incoming_trade_risk import (
    affordable_build_points, hand_after_trade, point_build_options, possible_trade_hands,
)
from colonist_rl.planner.goal_trade import (
    _CITY, _CITY_AND_SETTLEMENT, _SETTLEMENT, _UNIT_CARDS, can_propose_goal_trade,
)
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.planner.priced_trade import _prices, protected_priced_trade_decision
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites

HERE = Path(__file__).resolve().parent
FEATURES = (
    "extra_card_paid", "new_point_build", "new_road_or_dev", "best_recipe_progress",
    "production_given_minus_requested", "recipient_requested_card_availability",
    "recipient_offered_card_scarcity", "recipient_public_points",
)
POINTS = frozenset(("BUILD_CITY", "BUILD_SETTLEMENT"))
EXPANSION = frozenset(("BUILD_ROAD", "BUY_DEVELOPMENT_CARD"))


def offer_key(offer):
    return offer.recipient, offer.give, offer.receive


def is_affordable(hand, cost):
    return all(n >= k for n, k in zip(hand, cost, strict=True))


def has_dev_stock(view):
    if any(a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions):
        return True
    # Each spent non-knight action card can disappear from the visible hand
    # counts once. Subtract their entire initial supply as a conservative bound.
    other_actions = sum(n for kind, n in zip(DEVELOPMENT_CARDS, view.rules.development_cards, strict=True)
                        if kind not in ("KNIGHT", "VICTORY_POINT"))
    upper_removed = other_actions + sum(p.development_count + p.played_knights for p in view.players)
    return sum(view.rules.development_cards) > upper_removed


def spend_options(view):
    actor = view.player_id
    own = next(p for p in view.players if p.player_id == actor)
    possible = {
        "BUILD_CITY": own.cities_left and any(b.owner == actor and b.level == 1 for b in view.buildings),
        "BUILD_SETTLEMENT": own.settlements_left and connected_settlement_sites(view.board, view.buildings, view.roads, actor),
        "BUILD_ROAD": own.roads_left and connectable_road_edges(view.board, view.buildings, view.roads, actor),
        "BUY_DEVELOPMENT_CARD": has_dev_stock(view),
    }
    return {kind: PUBLIC_BUILD_COSTS[kind] for kind, allowed in possible.items() if allowed}


def build_kinds(hand, options):
    return frozenset(k for k, cost in options.items() if is_affordable(hand, cost))


def progress(hand, options):
    return max((sum(min(n, k) for n, k in zip(hand, cost, strict=True))/sum(cost)
                for cost in options.values()), default=0.0)


def production_shares(view):
    production = np.zeros(5)
    level = {b.vertex: b.level for b in view.buildings if b.owner == view.player_id}
    for tile in view.board.tiles:
        if tile.number and tile.id != view.robber_tile:
            buildings = sum(level.get(v, 0) for v in view.board.tile_vertices[tile.id])
            production[RESOURCES.index(tile.resource)] += buildings * (6 - abs(7 - tile.number))
    return production / max(1.0, float(production.sum()))


def eligible_turn(view):
    c = view.context
    return (c.kind in ("TURN", "PLAY_TURN") and c.actor == c.turn_owner == view.player_id
            and c.has_rolled and not (c.offer or c.free_roads or c.discard_remaining)
            and any(a.kind == "END_TURN" for a in view.legal_actions))


def design(view, options=None, allowed=None):
    """Each row is one legal offer to one named recipient; labels are external."""
    if not eligible_turn(view):
        return [], np.empty((0, len(FEATURES)))
    if options is None:
        options = spend_options(view)
    before = build_kinds(view.hand, options)
    pre_progress = progress(view.hand, options)
    pips = production_shares(view)
    beliefs = {b.player_id:b for b in view.beliefs}
    public = {p.player_id:p for p in view.players}
    nplayers = len(view.players)
    # Relative order makes equal-score dispatch invariant to cyclic seat relabeling.
    partners = sorted(view.context.eligible_partners, key=lambda p:(p-view.player_id) % nplayers)
    availability = {}
    for p in partners:
        expected = beliefs[p].expected if p in beliefs else (public[p].resource_count/5,)*5
        availability[p] = tuple(min(1.0, max(0.0, n)) for n in expected)
    offers, features = [], []
    for give in _prices(view.hand):
        size = sum(give)
        given = [(j,n/size) for j,n in enumerate(give) if n]
        give_supply = sum(pips[j]*fraction for j,fraction in given)
        for i,receive in enumerate(_UNIT_CARDS):
            if give[i]:
                continue
            after = hand_after_trade(view.hand,give,receive)
            after_kinds = build_kinds(after,options)
            new = after_kinds-before
            if allowed is not None and (len(after_kinds)<=len(before) or not (new & allowed)):
                continue
            own_features = (size-1, bool(new & POINTS), bool(new & EXPANSION),
                            progress(after,options)-pre_progress, give_supply-pips[i])
            for p in partners:
                a = availability[p]
                features.append((*own_features, a[i], sum(fraction*(1-a[j]) for j,fraction in given),
                                 public[p].victory_points/view.rules.victory_points))
                offers.append(TradeOffer(f"choice-{view.player_id}-{view.context.version}",view.player_id,p,give,receive))
    return offers, np.asarray(features,dtype=float).reshape(-1,len(FEATURES))


def rival_can_pay_safely(view, offer):
    """Screen for an immediate building-point finish in the parent's public hand model."""
    seat = offer.recipient
    plausible = possible_trade_hands(view, seat, required=offer.receive)
    if not plausible:
        return False
    points_needed = view.rules.victory_points - next(p.victory_points for p in view.players if p.player_id == seat)
    # Maximum in this family is an upgraded city plus a settlement cutting a road.
    if points_needed > 4:
        return True
    options = point_build_options(view, seat)
    costs = dict(options)
    if _CITY in costs and _SETTLEMENT in costs:
        options += ((_CITY_AND_SETTLEMENT,costs[_CITY]+costs[_SETTLEMENT]),)
    for hand in plausible:
        after = hand_after_trade(hand,offer.receive,offer.give)
        if affordable_build_points(hand,options) < points_needed <= affordable_build_points(after,options):
            return False
    return True


@dataclass(frozen=True)
class HumanChoiceRanker:
    weights: tuple[float, ...]

    @classmethod
    def load(cls, path=None):
        data = json.loads(Path(path or HERE/"learned-choice.json").read_text())
        if tuple(data["features"]) != FEATURES or len(data["weights"]) != len(FEATURES):
            raise ValueError("incompatible learned choice weights")
        if not np.isfinite(data["weights"]).all():
            raise ValueError("nonfinite learned choice weights")
        return cls(tuple(data["weights"]))

    def rank(self, view):
        """Conditional probabilities across affordable offers, given an offer was made."""
        offers, x = design(view)
        if not offers:
            return []
        scores = x @ np.asarray(self.weights)
        masses = np.exp(scores-scores.max())
        prob = masses/masses.sum()
        return [(offers[i],float(prob[i])) for i in np.argsort(-scores,kind="stable")]

    def top_offer(self, view):
        ranks = self.rank(view)
        return ranks[0][0] if ranks else None

    def fallback(self, view):
        if sum(view.hand) < 2 or not can_propose_goal_trade(view):
            return None
        options = spend_options(view)
        before = build_kinds(view.hand,options)
        available = EXPANSION.intersection(options)-before
        for action in view.legal_actions:
            if action.kind=="MARITIME_TRADE":
                bank_hand = hand_after_trade(view.hand,action.give,action.receive)
                available -= build_kinds(bank_hand,options)
        if not available:
            return None
        offers, x = design(view, options=options, allowed=available)
        if not offers:
            return None
        scores = x @ np.asarray(self.weights)
        for i in np.argsort(-scores,kind="stable"):
            if rival_can_pay_safely(view,offers[i]):
                return offers[i]
        return None


class LearnedFallbackPolicy(PlannerPolicy):
    trade_identity = "protected-pricing+conditional-logit-road-dev-v1"

    def __init__(self, ranker=None):
        super().__init__()
        self.ranker = ranker if ranker is not None else HumanChoiceRanker.load()

    def propose(self, view: Observation):
        incumbent = protected_priced_trade_decision(view,finisher=self._finisher)
        if incumbent.offer is not None or incumbent.blocked_offer is not None:
            return incumbent.offer
        offer = self.ranker.fallback(view)
        if offer is None:
            return None
        if (immediate_win_action(view) is not None or self._finisher.pending_proof(view) is not None
                or search_turn_win(view).proof is not None):
            return None
        return offer


def make_policy():
    return LearnedFallbackPolicy()
