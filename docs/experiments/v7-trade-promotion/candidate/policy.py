"""Reprice learned offers by the time needed to complete v7's named settlement."""

from math import log1p

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Observation, TradeOffer
from colonist_rl.incoming_trade_risk import hand_after_trade
from colonist_rl.planner import learned_trade as learned
from colonist_rl.planner.destination_roads import _routes
from colonist_rl.planner.road_plan_value import (
    ROAD_COST,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    first_affordable,
    maritime_ratios,
)
from colonist_rl.trades import validate_trade_offer


def target_distance(view, plan):
    if plan is None or plan.target is None:
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    if (not own.settlements_left or view.own_victory_points >= view.rules.victory_points - 3
            or max(p.victory_points for p in view.players) >= view.rules.victory_points - 1):
        return None
    paths = _routes(view, min(1, own.roads_left)).get(plan.target)
    return len(paths[0]) if paths else None


def _income_and_ports(view):
    board = board_production(view.board)
    production = np.zeros_like(board.by_site_and_roll[0])
    homes = [b for b in view.buildings if b.owner == view.player_id]
    for b in homes:
        production += b.level * board.by_site_and_roll[b.vertex]
    return _own_turn_income(production), maritime_ratios(board.ports, [b.vertex for b in homes])


def _wait(hand, newly_funded, distance, income, ratios):
    full_cost = SETTLEMENT_COST + distance * ROAD_COST
    cards = np.asarray(hand)
    # Cover the connector and settlement together. The eventual site confers its
    # production and port only after the settlement has been paid for.
    first = first_affordable(income + cards, full_cost, ratios)
    if first[0] == 0 or (distance == 1 and np.all(cards >= ROAD_COST)):
        return float(first.mean())
    if "BUY_DEVELOPMENT_CARD" in newly_funded:
        cards = cards - PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"]
    elif distance == 0 and "BUILD_ROAD" in newly_funded:
        cards = cards - ROAD_COST
    return float(first_affordable(income + cards, full_cost, ratios).mean())


def pricing_menu(view, distance):
    """Return the installed fallback prices, their base logits and destination ETAs."""
    options = learned._spend_options(view)
    before = learned._affordable_kinds(view.hand, options)
    needed = learned._EXPANSION.intersection(options) - before
    for action in view.legal_actions:
        if action.kind == "MARITIME_TRADE":
            bank_hand = hand_after_trade(view.hand, action.give, action.receive)
            needed -= learned._affordable_kinds(bank_hand, options)
    income, ratios = _income_and_ports(view)
    production = learned._production_shares(view)
    prior_progress = learned._progress(view.hand, options)
    players = {p.player_id: p for p in view.players}
    beliefs = {b.player_id: b.expected for b in view.beliefs}
    partners = sorted(view.context.eligible_partners, key=lambda p: (p - view.player_id) % len(players))
    availability = {
        p: tuple(min(1.0, max(0.0, n)) for n in beliefs.get(p, (players[p].resource_count/5,) * 5))
        for p in partners
    }
    prices, features, turns = [], [], []
    for give in learned._prices(view.hand):
        size = sum(give)
        paid = [(i, n / size) for i, n in enumerate(give) if n]
        given_supply = sum(production[i] * share for i, share in paid)
        for j, receive in enumerate(learned._UNIT_CARDS):
            if give[j]:
                continue
            after = hand_after_trade(view.hand, give, receive)
            kinds = learned._affordable_kinds(after, options)
            new = kinds - before
            if len(kinds) <= len(before) or not (new & needed):
                continue
            eta = _wait(after, new, distance, income, ratios)
            focal = (
                size - 1, bool(new & learned._POINTS), bool(new & learned._EXPANSION),
                learned._progress(after, options) - prior_progress, given_supply - production[j],
            )
            for p in partners:
                avail = availability[p]
                scarcity = sum(share * (1 - avail[i]) for i, share in paid)
                prices.append(TradeOffer(
                    f"choice-{view.player_id}-{view.context.version}", view.player_id, p, give, receive
                ))
                features.append((*focal, avail[j], scarcity, players[p].victory_points / view.rules.victory_points))
                turns.append(eta)
    logits = np.asarray(features, dtype=float).reshape(-1, len(learned._WEIGHTS)) @ learned._WEIGHTS
    return prices, logits, turns


def rerank(view, incumbent, distance):
    offers, logits, turns = pricing_menu(view, distance)
    scores = logits - np.asarray([log1p(t) for t in turns])
    for i in np.argsort(-scores, kind="stable"):
        offer = offers[i]
        if offer == incumbent:
            return incumbent
        if validate_trade_offer(offer, view, view.context) and learned._recipient_can_trade(view, offer):
            return offer
    raise AssertionError("Guarded native fallback missing from the reconstructed ranking")


class CandidatePlanner(learned.LearnedTradePlanner):
    """Use the installed winner and receiver checks before changing a learned price."""

    trade_identity = "protected-pricing+conditional-logit-road-dev-destination-v1"

    def propose(self, view: Observation) -> TradeOffer | None:
        offer = super().propose(view)
        if offer is None or not offer.offer_id.startswith("choice-"):
            return offer
        distance = target_distance(view, self.destination_plan)
        return offer if distance is None else rerank(view, offer, distance)
