"""V10 outgoing trade policy, with a V9 direct-price fallback and learned seller preferences.

The proposer may ask for two cards once per turn while it still has a second
invitation. Ordinary moves, replies to incoming offers, and recipient selection
remain the responsibility of the supplied player and its dynamic market.
"""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from math import exp

import numpy as np

from .contracts import Action, ResourceVector
from .dynamic_market import QuoteRequest
from .dynamic_trade_policy import (
    DynamicTradePolicy,
    _best_quote,
    _continuation_values,
    _prices_for_goals,
    _Purchases,
)
from .negotiated_pricing import _round
from .planner.priced_trade import _prices
from .planner.v9_learned import _DEVELOPMENT_RECIPE_COLUMNS, COST, LocalEconomy, features
from .planner.v9_neural_value import score_features

# The three response models are pooled for every unknown partner. Public replies
# subsequently distinguish economic sensitivity from routine refusal.
_PRIOR = np.array((0.55, 0.35, 0.1))
_UNITS = np.eye(5, dtype=int)


@dataclass(frozen=True)
class _Terms:
    give: ResourceVector
    receive: ResourceVector


def _alternatives(view, base, samples, history):
    """Add a second requested card, including resources for a subsequent purchase."""
    stock = np.maximum.reduce([h.max(axis=0) for h in samples.values()])
    inverse = {(t.receive, t.give) for t in history.settled}
    if base is None:
        payments = [tuple(map(int, x)) for i, x in enumerate(_UNITS) if view.hand[i]]
    else:
        payments = [base.give]
        if sum(base.give) == 2:
            payments.extend(tuple(map(int, x)) for i, x in enumerate(_UNITS) if base.give[i])
    options = []
    for pay in payments:
        wanted = np.where(np.array(pay) > 0, 0, np.minimum(2, stock))
        for ask in _prices(tuple(wanted)):
            if sum(ask) != 2 or (pay, ask) in inverse:
                continue
            if base is not None and any(h < c for h, c in zip(ask, base.receive)):
                continue
            if base is None or (pay, ask) != (base.give, base.receive):
                options.append(_Terms(pay, ask))
    return options


def _all_values(views):
    """One neural pass over all physically affordable buyer/seller afterstates."""
    contexts = []
    cards = []
    dest = []
    counts = []
    mapped = []
    offset = 0
    for economy, holdings in views:
        counts.append(len(holdings))
        local = np.arange(len(holdings)) + offset
        offset += len(holdings)
        contexts.append(economy.root)
        cards.append(holdings)
        dest.append(local)
        mapped.append(np.full(len(local), len(contexts) - 1))
        for (kind, _), outcome in economy.options.items():
            after = holdings - COST[kind]
            mask = (after >= 0).all(1)
            if mask.any():
                contexts.append(outcome)
                cards.append(after[mask])
                dest.append(local[mask])
                mapped.append(np.full(mask.sum(), len(contexts) - 1))
    idx = np.concatenate(mapped)
    h = np.concatenate(cards)

    def field(name):
        return np.asarray([getattr(s, name) for s in contexts])[idx]

    design = features(
        field("points"),
        field("cards"),
        field("knights"),
        field("army"),
        field("road_award"),
        field("length"),
        np.asarray([bool(s.sites) for s in contexts])[idx],
        np.asarray([len(s.homes) for s in contexts])[idx],
        field("cities"),
        h,
        field("income"),
        field("ratios"),
        field("turn"),
    )
    empty = ~field("development_available")
    if empty.any():
        design[np.ix_(empty, _DEVELOPMENT_RECIPE_COLUMNS)] = 0
    values = np.full(offset, -np.inf)
    np.maximum.at(values, np.concatenate(dest), score_features(design))
    return np.split(values, np.cumsum(counts)[:-1])


@lru_cache(maxsize=4096)
def _sample_bounds(lower, upper, count):
    """Decode the eight public-hand ranks sampled by V9, avoiding 88 unused rows."""
    if (
        count < 0
        or sum(lower) > count
        or sum(upper) < count
        or any(lo > hi for lo, hi in zip(lower, upper))
    ):
        return np.empty((0, 5), int)
    # Suffix counts for a bounded integer composition, computed by running sums.
    ways = [[0] * (count + 1) for _ in range(6)]
    ways[-1][0] = 1
    for k in range(4, -1, -1):
        total = 0
        following = ways[k + 1]
        lo, hi = lower[k], upper[k]
        for left in range(count + 1):
            if left >= lo:
                total += following[left - lo]
            if left > hi:
                total -= following[left - hi - 1]
            ways[k][left] = total
    n = ways[0][count]
    support = min(96, n)
    sample = min(8, support)
    hands = np.empty((sample, 5), int)
    for i in range(sample):
        rank96 = (2 * i + 1) * support // (2 * sample)
        rank = (2 * rank96 + 1) * n // (2 * support)
        rem = count
        for j, (lo, hi) in enumerate(zip(lower, upper)):
            for card in range(lo, min(hi, rem) + 1):
                size = ways[j + 1][rem - card]
                if rank < size:
                    hands[i, j] = card
                    rem -= card
                    break
                rank -= size
    return hands


def _market_samples(view):
    beliefs = {b.player_id: b for b in view.beliefs}
    players = {p.player_id: p for p in view.players}
    result = {}
    for seat in view.context.eligible_partners:
        belief = beliefs.get(seat)
        if belief is not None and belief.lower == belief.upper:
            h = np.asarray([belief.lower], dtype=int)
        else:
            lo = belief.lower if belief is not None else (0,) * 5
            ceiling = belief.upper if belief is not None else view.rules.bank_resources
            hi = tuple(
                min(
                    b,
                    cap
                    - own
                    - sum(
                        other.lower[i]
                        for s, other in beliefs.items()
                        if s not in (view.player_id, seat)
                    ),
                )
                for i, (cap, own, b) in enumerate(
                    zip(view.rules.bank_resources, view.hand, ceiling)
                )
            )
            h = _sample_bounds(lo, hi, players[seat].resource_count)
        if len(h):
            result[seat] = h
    return result


class _MarketView:
    def __init__(self, view):
        self.view = view
        self.purchases = {}
        self.economies = {}
        self.samples = _market_samples(view)
        h = np.asarray(view.hand)
        self.outside = np.asarray(
            [h, *[h - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"]]
        )
        self.outside_value = self.purchase(view.player_id).evaluate(self.outside).max()

    def purchase(self, seat):
        if seat not in self.purchases:
            self.purchases[seat] = _Purchases(self.view, seat)
        return self.purchases[seat]

    def economy(self, seat, hand):
        if seat not in self.economies:
            self.economies[seat] = LocalEconomy(self.view, seat, hand)
        return self.economies[seat]


class V10MarketPolicy(DynamicTradePolicy):
    trade_identity = "v10-adaptive-market"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()
        self._log_evidence = {}
        self._last = None
        self._probe_turn = None
        self._position = None

    def _weights(self, seat):
        evidence = self._log_evidence.get(seat, np.zeros(len(_PRIOR)))
        mass = _PRIOR * np.exp(np.clip(evidence - evidence.max(), -5, 0))
        return mass / mass.sum()

    def _learn(self, turn, history):
        """Update only from a newly settled deal or an explicit refusal of these terms."""
        if self._last is None:
            return
        old_turn, quote, predictions, existing_deals = self._last
        self._last = None
        if old_turn != turn:
            return
        accepting = {
            t.recipient
            for t in history.settled
            if t.offer_id not in existing_deals
            and t.give == quote.give
            and t.receive == quote.receive
        }
        for seat in quote.audience:
            accepted = seat in accepting
            if not accepted and (seat, quote.give, quote.receive) not in history.declined:
                continue
            p = np.clip(predictions[seat], 0.025, 0.975)
            current = self._log_evidence.get(seat, np.zeros(len(_PRIOR)))
            self._log_evidence[seat] = 0.95 * current + 0.6 * np.log(p if accepted else 1 - p)
            self.research_changes["consents_observed" if accepted else "refusals_observed"] += 1

    def propose_quote(self, view, history):
        ctx = view.context
        self._learn(ctx.turn_number, history)
        if (
            history.remaining <= 0
            or ctx.kind not in ("PLAY_TURN", "TURN")
            or ctx.actor != ctx.turn_owner
            or ctx.actor != view.player_id
            or not ctx.has_rolled
            or ctx.offer is not None
            or ctx.discard_remaining
            or ctx.free_roads
            or not ctx.eligible_partners
            or not any(view.hand)
            or Action("END_TURN") not in view.legal_actions
        ):
            return None
        if self._position is None or self._position.view != view:
            self._position = _MarketView(view)
        pos = self._position
        inverse = {(t.receive, t.give) for t in history.settled}
        own = pos.purchase(view.player_id)
        prices = [
            p
            for p in _prices_for_goals(view.hand, own.recipes)
            if (p.give, p.receive) not in inverse
        ]
        # Keep a submission available for direct terms if the richer quote fails.
        probe = history.remaining >= 2 and self._probe_turn != ctx.turn_number
        if (not prices and not probe) or self._has_finish(view):
            return None
        base = self._direct(view, history, prices) if prices and pos.samples else None
        if not probe:
            return base
        choice = self._quote(view, history, base)
        if choice != base:
            self._probe_turn = ctx.turn_number
            self.research_changes[
                "premium_in_place_of_direct" if base else "new_two_card_sale"
            ] += 1
        return choice

    def _direct(self, view, history, prices):
        """Score V9 direct terms, sharing purchase geometry and samples with the surplus quote."""
        pos = self._position
        actor = view.player_id
        own = pos.purchase(actor)
        partners = list(view.context.eligible_partners)
        give = np.asarray([p.give for p in prices])
        receive = np.asarray([p.receive for p in prices])
        after = np.asarray(view.hand) - give + receive
        value = own.evaluate(after)
        gain = value - pos.outside_value
        stock = {s: (h > 0).mean(0) for s, h in pos.samples.items()}
        odds = np.zeros((len(partners), len(prices)))
        utility = np.zeros_like(odds)
        vp = {p.player_id: p.victory_points for p in view.players}
        for j, seat in enumerate(partners):
            if seat not in pos.samples:
                continue
            h = pos.samples[seat]
            seller = pos.purchase(seat)
            ready = (h[None, :, :] >= receive[:, None, :]).all(-1)
            if not ready.any():
                continue
            future = np.maximum(0, h[None, :, :] + (give - receive)[:, None, :])
            benefit = seller.evaluate(future) - seller.evaluate(h)
            their_risk = np.clip(np.exp(0.35 * (vp[actor] - vp[seat])) / 3, 0.12, 1)
            our_risk = np.clip(np.exp(0.35 * (vp[seat] - view.own_victory_points)) / 3, 0.12, 1)
            willing = ready / (
                1 + np.exp(np.clip(-6 * (benefit - their_risk * gain[:, None]), -40, 40))
            )
            odds[j] = willing.mean(axis=1)
            swing = (
                gain[:, None]
                - our_risk * np.maximum(benefit, 0)
                - 3 * (seller.can_win(future) & ~seller.can_win(h))
            )
            utility[j] = (willing * swing).mean(1) / np.maximum(odds[j], 1e-12)
            if history.remaining >= 2:
                supply = (willing[..., None] * (future > 0)).sum(1) / np.maximum(
                    willing.sum(axis=1, keepdims=True), 1e-12
                )
                for other, available in stock.items():
                    if other != seat:
                        supply = np.maximum(supply, available)
                utility[j] += _continuation_values(own, prices, after, value, supply)
            for i, p in enumerate(prices):
                if (seat, p.give, p.receive) in history.declined:
                    odds[j, i] = 0
        return _best_quote(prices, partners, odds, utility)

    def _quote(self, view, history, base):
        pos = self._position
        actor = view.player_id
        players = {p.player_id: p for p in view.players}
        partners = list(view.context.eligible_partners)
        samples = pos.samples
        if not samples:
            return base
        alternatives = _alternatives(view, base, samples, history)
        if not alternatives:
            return base
        own = pos.purchase(actor)
        hand = np.asarray(view.hand)
        give = np.asarray([p.give for p in alternatives])
        receive = np.asarray([p.receive for p in alternatives])
        after = hand - give + receive
        allowed = np.maximum.reduce(
            [
                (hands[None, :, :] >= receive[:, None, :]).all(axis=-1).mean(axis=1)
                for hands in samples.values()
            ]
        )
        outside = pos.outside
        outside_val = pos.outside_value
        rough = own.evaluate(after) - outside_val
        preliminary = allowed * (rough + 0.12 * (receive.sum(1) - give.sum(1)))
        shortlist = np.argsort(-preliminary, kind="stable")[:8]
        options = [alternatives[k] for k in shortlist if preliminary[k] > 0.015]
        if not options:
            return base
        if base is not None:
            options.insert(0, _Terms(base.give, base.receive))
        give = np.array([p.give for p in options])
        receive = np.array([p.receive for p in options])
        after = hand - give + receive
        rough = own.evaluate(after) - outside_val
        inputs = [(pos.economy(actor, hand), np.concatenate((after, outside)))]
        projected = {}
        ready = {}
        for s, h in samples.items():
            ready[s] = (h[None, :, :] >= receive[:, None, :]).all(axis=-1)
            if not ready[s].any():
                continue
            projected[s] = np.maximum(0, h[None, :, :] + (give - receive)[:, None, :])
            inputs.append((pos.economy(s, h[0]), np.concatenate((projected[s].reshape(-1, 5), h))))
        values = _all_values(inputs)
        count = len(options)
        home = values[0][:count] - values[0][count:].max()
        interest = 0.65 * rough + 1.5 * home + 0.13 * (receive.sum(1) - give.sum(1))
        odds = np.zeros((count, len(partners)))
        utility = np.zeros_like(odds)
        expert = np.zeros((*odds.shape, 3))
        for s, vals in zip(projected, values[1:], strict=True):
            j = partners.index(s)
            h = samples[s]
            n = len(h)
            available = ready[s]
            future = projected[s]
            benefit = vals[:-n].reshape(count, n) - vals[-n:]
            delta = players[actor].victory_points - players[s].victory_points
            weight = float(np.clip(exp(0.35 * delta) / 3, 0.12, 1))
            flex = 1 / (1 + np.exp(np.clip(-18 * (benefit - weight * home[:, None]), -45, 45)))
            seller = pos.purchase(s)
            direct_gain = seller.evaluate(future) - seller.evaluate(h)
            direct = (
                available
                / (1 + np.exp(np.clip(-6 * (direct_gain - weight * rough[:, None]), -40, 40)))
            ).mean(axis=1)
            expert[:, j, :] = np.stack(
                ((available * flex).mean(1), direct, 0.03 * available.mean(1)), axis=-1
            )
            # Combine learned neural willingness, V9 direct willingness, and low take-up.
            odds[:, j] = expert[:, j, :] @ self._weights(s)
            aid = (available * flex * np.maximum(0, benefit)).sum(1) / np.maximum(
                1.0e-8, (available * flex).sum(1)
            )
            utility[:, j] = interest - float(np.clip(exp(-0.35 * delta) / 3, 0.12, 1)) * 2 * aid
            winning = available & seller.can_win(future) & ~seller.can_win(h)
            odds[winning.any(1), j] = 0
            for i, t in enumerate(options):
                terms = (s, t.give, t.receive)
                if terms in history.attempted or terms in history.declined:
                    odds[i, j] = 0
        # Price in the reserved follow-up invitation, discounted for correlated refusals.
        best, record = base, None
        baseline_score = 0.0
        best_score = 0.06
        for i, t in enumerate(options):
            if i == 0 and base is not None:
                order = tuple(partners.index(s) for s in base.audience)
            else:
                order = tuple(
                    int(j)
                    for j in np.argsort(-utility[i], kind="stable")
                    if odds[i, j] > 0.07 and odds[i, j] * utility[i, j] > 0.025
                )
            if not order:
                continue
            fill, ev, _ = _round(odds[i], utility[i], order, (0.0,) * len(partners))
            ev -= 0.012 * (1 + len(order))
            if i == 0 and base is not None:
                baseline_score = max(0, ev)
                best_score = baseline_score + 0.045
                record = i
                continue
            score = ev + (1 - fill) * baseline_score * 0.65
            if score > best_score:
                best_score, record = score, i
                best = QuoteRequest(tuple(partners[j] for j in order), t.give, t.receive)
        if record is not None:
            predictions = {s: expert[record, j] for j, s in enumerate(partners)}
            self._last = (
                view.context.turn_number,
                best,
                predictions,
                {t.offer_id for t in history.settled},
            )
        return best
