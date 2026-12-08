"""Purchase-driven player trading using only the proposing seat's observation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from .contracts import Action, Observation, ResourceVector
from .dynamic_market import Quote, QuoteRequest, TurnHistory
from .incoming_trade_risk import point_build_options, possible_trade_hands
from .planner.exact_trade import spend_options
from .planner.immediate_turn_win import immediate_win_action
from .planner.opening_portfolios import _port_ratios
from .planner.priced_trade import _prices
from .planner.road_building_finish import find_road_building_finish
from .planner.turn_win_search import search_turn_win


@dataclass(frozen=True)
class _Price:
    give: ResourceVector
    receive: ResourceVector
    # Potential second legs, each reserved against a physically available purchase.
    followups: tuple[tuple[int, int], ...]  # resource to pay, resource to obtain


@lru_cache(maxsize=4096)
def _prices_for_goals(hand, costs):
    candidates = {}
    for cost in costs:
        short = tuple(max(0, n - h) for n, h in zip(cost, hand))
        if not 1 <= sum(short) <= 2:
            continue
        spare = tuple(max(0, h - n) for h, n in zip(hand, cost))
        for give in _prices(spare):
            for receive in _prices(short):
                followups = candidates.setdefault((give, receive), set())
                missing = tuple(m - r for m, r in zip(short, receive))
                if sum(missing) == 1:
                    need = missing.index(1)
                    followups.update((i, need) for i in range(5) if spare[i] > give[i])
    return tuple(_Price(g, r, tuple(sorted(legs))) for (g, r), legs in candidates.items())


class _Purchases:
    """Rate available purchases, proportional progress, stock left over, and port financing."""

    def __init__(self, view, seat):
        player = next(p for p in view.players if p.player_id == seat)
        mine = seat == view.player_id
        options = spend_options(view if mine else replace(view, player_id=seat, legal_actions=()))
        self.recipes = tuple(options.values())
        self.costs = np.asarray(self.recipes, dtype=int).reshape(-1, 5)
        self.bank = None if view.bank is None else np.asarray(view.bank)
        self.ratios = np.asarray(_port_ratios(view, seat))
        points = view.own_victory_points if mine else player.victory_points
        target = view.rules.victory_points
        early = max(0, 1 - points / target)
        army_close = player.played_knights + 1 >= max(
            p.played_knights for p in view.players if p.player_id != seat
        )
        rewards = {
            "BUILD_CITY": 1.03 + 0.86 * early,
            "BUILD_SETTLEMENT": 1.03 + 0.72 * early,
            "BUY_DEVELOPMENT_CARD": 0.68 + 0.17 * army_close,
            "BUILD_ROAD": 0.32 + 0.14 * early,
        }
        awards = dict(point_build_options(view, seat)) if player.longest_road >= 4 else {}
        gains = [
            awards.get(cost, int(kind in ("BUILD_CITY", "BUILD_SETTLEMENT")))
            for kind, cost in options.items()
        ]
        self.winning = np.array([points + gain >= target and gain > 0 for gain in gains], bool)
        self.reward = (
            np.array([max(rewards[k], float(gain)) for k, gain in zip(options, gains)])
            + 4 * self.winning
        )

    def evaluate(self, hands):
        hands = np.asarray(hands)
        value = 0.09 * np.minimum(hands, 3).sum(-1) + 0.035 * np.maximum(0, hands - 3).sum(-1)
        if not self.recipes:
            return value
        delta = hands[..., None, :] - self.costs
        missing = np.maximum(-delta, 0)
        required = missing.sum(-1)
        credits = (np.maximum(delta, 0) // self.ratios).sum(-1)
        purchasable = required if self.bank is None else np.minimum(missing, self.bank).sum(-1)
        bought = np.minimum(credits, purchasable)
        purchase = self.reward * np.power(0.52, required - bought) - 0.20 * bought
        return value + np.maximum(0, purchase.max(-1))

    def can_win(self, hands):
        return (np.asarray(hands)[..., None, :] >= self.costs[self.winning]).all(-1).any(-1)


def _public_hands(view, seat):
    belief = next((b for b in view.beliefs if b.player_id == seat), None)
    if belief is not None and belief.lower == belief.upper:
        return np.asarray([belief.lower], dtype=int)
    hands = possible_trade_hands(view, seat)
    n = min(len(hands), 8)
    return np.asarray([hands[(2 * i + 1) * len(hands) // (2 * n)] for i in range(n)]).reshape(-1, 5)


def _continuation_values(own, prices, after, values, supply):
    """A later deal can fail. Credit only a fraction of its improvement over the stranded hand."""
    branches = [(i, pay, get) for i, p in enumerate(prices) for pay, get in p.followups]
    upside = np.zeros(len(prices))
    if branches:
        index, pay, get = np.asarray(branches).T
        future = after[index].copy()
        future[np.arange(len(index)), pay] -= 1
        future[np.arange(len(index)), get] += 1
        gain = np.maximum(0, own.evaluate(future) - values[index] - 0.12)
        np.maximum.at(upside, index, 0.35 * supply[index, get] * gain)
    return upside


def _partner_values(view, seat, hands, give, receive, buyer_gain, *, weights=None, by_hand=False):
    """Estimate both willingness and what funding this particular opponent costs the buyer."""
    economy = _Purchases(view, seat)
    payable = (hands[None, :, :] >= receive[:, None, :]).all(-1)
    after = np.maximum(0, hands[None, :, :] + (give - receive)[:, None, :])
    benefits = economy.evaluate(after) - economy.evaluate(hands)
    score = next(p.victory_points for p in view.players if p.player_id == seat)
    # A trailing seller has more reason to refuse a deal that helps the leader.
    public_buyer = next(p.victory_points for p in view.players if p.player_id == view.player_id)
    their_risk = np.clip(np.exp(0.35 * (public_buyer - score)) / 3, 0.12, 1.0)
    our_risk = np.clip(np.exp(0.35 * (score - view.own_victory_points)) / 3, 0.12, 1.0)
    willingness = payable / (
        1 + np.exp(np.clip(-6 * (benefits - their_risk * buyer_gain[:, None]), -40, 40))
    )
    # Keep the original equal-sample calculation for archived observations.
    measure = willingness if weights is None else willingness * weights[None, :]
    odds = measure.mean(axis=1) if weights is None else measure.sum(axis=1)
    risk = our_risk * np.maximum(benefits, 0)
    swing = buyer_gain[:, None] - risk
    # A known supplier who can finish on its next turn is a costly trading partner.
    newly_winning = economy.can_win(after) & ~economy.can_win(hands)
    swing -= 3.0 * newly_winning
    expected = (measure * swing).mean(axis=1) if weights is None else (measure * swing).sum(axis=1)
    utility = expected / np.maximum(odds, 1e-12)
    remaining_supply = (measure[..., None] * (after > 0)).sum(axis=1) / np.maximum(
        measure.sum(axis=1, keepdims=True), 1e-12
    )
    if by_hand:
        return odds, utility, remaining_supply, willingness
    return odds, utility, remaining_supply


class _ForecastHands:
    """Weighted seller hands, with cross-seat indices only for joint pricing."""

    def __init__(self, posterior, partners, *, joint_pricing):
        self.world_weights = (
            np.asarray(posterior.weights) if joint_pricing and len(posterior.weights) > 1 else None
        )
        self.marginals = {}
        self.world_indices = {}
        for seat in partners:
            marginal = posterior.marginal(seat)
            if not joint_pricing:
                # Identical marginal laws use the same numerical summation order.
                marginal = sorted(marginal)
            self.marginals[seat] = (
                np.array([hand for hand, _ in marginal]),
                np.array([weight for _, weight in marginal]),
            )
            if self.world_weights is not None:
                index = posterior.player_ids.index(seat)
                positions = {hand: i for i, (hand, _) in enumerate(marginal)}
                self.world_indices[seat] = [positions[state[index]] for state in posterior.states]

    def evaluate(self, view, seat, give, receive, gain):
        hands, weights = self.marginals[seat]
        if self.world_weights is None:
            odds, utility, supply = _partner_values(
                view, seat, hands, give, receive, gain, weights=weights
            )
            return odds, utility, supply, None
        odds, utility, supply, willingness = _partner_values(
            view, seat, hands, give, receive, gain, weights=weights, by_hand=True
        )
        return odds, utility, supply, willingness[:, self.world_indices[seat]]


def _best_quote(prices, partners, odds, utility, *, by_world=None, weights=None):
    # Compute the value of each audience in preference order. A conservative
    # overlap estimate discounts adding recipients with correlated willingness.
    # Each extra invitee incurs a small cost even when someone else takes the deal.
    order = np.argsort(-utility, axis=0, kind="stable")
    probs = np.take_along_axis(odds, order, axis=0)
    gains = np.take_along_axis(utility, order, axis=0)
    # Mix independent and shared willingness thresholds conditional on the holdings
    # in each world. Two sellers cannot simultaneously supply the same lone card.
    if by_world is not None:
        probs = np.take_along_axis(by_world, order[..., None], axis=0)
    unfilled = np.ones_like(probs[0])
    max_odds = np.zeros_like(probs[0])
    expected = np.zeros(len(prices))
    audiences = [[] for _ in prices]
    columns = np.arange(len(prices))
    for rank in range(len(partners)):
        p = probs[rank]
        incremental = 0.7 * unfilled * p + 0.3 * np.maximum(0, p - max_odds)
        if by_world is not None:
            incremental = incremental @ weights
        surplus = incremental * gains[rank] - 0.012
        include = surplus > 0
        expected += np.maximum(0, surplus)
        selected = include if by_world is None else include[:, None]
        unfilled *= np.where(selected, 1 - p, 1)
        max_odds = np.where(selected, np.maximum(max_odds, p), max_odds)
        for i in columns[include]:
            audiences[i].append(partners[order[rank, i]])
    best = int(np.argmax(expected))
    if expected[best] <= 0.01:
        return None
    return QuoteRequest(tuple(audiences[best]), prices[best].give, prices[best].receive)


class DynamicTradePolicy:
    """Delegate ordinary moves and incoming replies to the seat's playing policy."""

    trade_identity = "purchase-market-v1"
    uses_hand_forecast = False
    joint_hand_pricing = False

    def __init__(self, stock):
        self.stock = stock

    def act(self, view):
        return self.stock.act(view)

    def _has_finish(self, view):
        if hasattr(self.stock, "_safe"):
            return self.stock._safe(view)
        finisher = getattr(self.stock, "_finisher", None)
        return (
            immediate_win_action(view) is not None
            or (finisher is not None and finisher.pending_proof(view) is not None)
            or search_turn_win(view).proof is not None
            or bool(find_road_building_finish(view))
        )

    def propose_quote(self, view: Observation, history: TurnHistory) -> QuoteRequest | None:
        ctx = view.context
        if (
            history.remaining <= 0
            or ctx.kind not in ("PLAY_TURN", "TURN")
            or view.player_id != ctx.actor
            or ctx.actor != ctx.turn_owner
            or not ctx.has_rolled
            or ctx.offer is not None
            or ctx.discard_remaining
            or ctx.free_roads
            or not ctx.eligible_partners
            or not any(view.hand)
            or Action("END_TURN") not in view.legal_actions
        ):
            return None
        own = _Purchases(view, view.player_id)
        # Avoid financing the table by undoing the same exchange with another partner.
        inverse = {(trade.receive, trade.give) for trade in history.settled}
        prices = [
            p
            for p in _prices_for_goals(view.hand, own.recipes)
            if (p.give, p.receive) not in inverse
        ]
        if not prices or self._has_finish(view):
            return None
        give = np.asarray([p.give for p in prices])
        receive = np.asarray([p.receive for p in prices])
        hand = np.asarray(view.hand)
        after = hand - give + receive
        value = own.evaluate(after)
        bank_hands = [
            hand - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"
        ]
        outside = own.evaluate(np.asarray([hand, *bank_hands])).max()
        partners = list(ctx.eligible_partners)
        forecast = self._forecast_hands(view, partners)
        if forecast is None:
            samples = {p: _public_hands(view, p) for p in partners}
            stock = {p: (h > 0).mean(axis=0) for p, h in samples.items() if len(h)}
        else:
            stock = {p: w @ (h > 0) for p, (h, w) in forecast.marginals.items()}
        if not stock:
            return None
        buyer_gain = value - outside
        odds = np.zeros((len(partners), len(prices)))
        utility = np.zeros_like(odds)
        by_world = []
        for i, seat in enumerate(partners):
            if seat not in stock:
                continue
            if forecast is None:
                odds[i], utility[i], remaining = _partner_values(
                    view, seat, samples[seat], give, receive, buyer_gain
                )
            else:
                odds[i], utility[i], remaining, rates = forecast.evaluate(
                    view, seat, give, receive, buyer_gain
                )
                if rates is not None:
                    by_world.append(rates)
            if history.remaining >= 2:
                # The first seller must still hold the card after taking this
                # price. Other players retain their original public estimates.
                for other, availability in stock.items():
                    if other != seat:
                        remaining = np.maximum(remaining, availability)
                utility[i] += _continuation_values(own, prices, after, value, remaining)
            for j, p in enumerate(prices):
                if (seat, p.give, p.receive) in history.declined:
                    odds[i, j] = 0
                    if by_world:
                        by_world[i][j] = 0
        if by_world:
            return _best_quote(
                prices,
                partners,
                odds,
                utility,
                by_world=np.array(by_world),
                weights=forecast.world_weights,
            )
        return _best_quote(prices, partners, odds, utility)

    def _forecast_hands(self, view, partners):
        posterior = view.hand_posterior if self.uses_hand_forecast else None
        if posterior is None:
            return None
        return _ForecastHands(posterior, partners, joint_pricing=self.joint_hand_pricing)

    @staticmethod
    def choose_partner(view: Observation, quote: Quote, willing) -> int | None:
        if quote.proposer != view.player_id or quote.version != view.context.version:
            return None
        eligible = set(willing)
        return next((p for p in quote.audience if p in eligible), None)


class ForecastTradePolicy(DynamicTradePolicy):
    """Price outgoing offers from the observer's weighted joint resource forecasts."""

    uses_hand_forecast = True
    joint_hand_pricing = True
    trade_identity = "purchase-market-v1+hand-forecast"
