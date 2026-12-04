"""Ask responsive sellers for surplus cards while reserving a normal V9 offer window."""

from collections import Counter
from dataclasses import dataclass
from math import exp

import numpy as np

from .contracts import Action
from .dynamic_market import QuoteRequest
from .dynamic_trade_policy import DynamicTradePolicy, _partner_values, _public_hands, _Purchases
from .negotiated_pricing import _round
from .planner.priced_trade import _prices
from .planner.v9_learned import COST, LocalEconomy
from .planner.v9_neural_value import inventory_values

# The three response models are pooled for every unknown partner. Public replies
# subsequently distinguish economic sensitivity from routine refusal.
_PRIOR = np.array((0.55, 0.35, 0.1))
_UNITS = np.eye(5, dtype=int)


def _value(economy, hands):
    """Batched V9 neural value of keeping the hand or making its best immediate purchase."""
    shape = hands.shape[:-1]
    hands = np.asarray(hands).reshape(-1, 5)
    value = inventory_values(economy.root, hands)
    for (kind, _), outcome in economy.options.items():
        after = hands - COST[kind]
        can = (after >= 0).all(axis=1)
        if can.any():
            value[can] = np.maximum(value[can], inventory_values(outcome, after[can]))
    return value.reshape(shape)


@dataclass(frozen=True)
class _Terms:
    give: tuple
    receive: tuple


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


class AdaptiveMarketPolicy(DynamicTradePolicy):
    trade_identity = "v10-adaptive-surplus-market"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()
        self._log_evidence = {}
        self._last = None
        self._probe_turn = None

    def _weights(self, seat):
        evidence = self._log_evidence.get(seat, np.zeros(len(_PRIOR)))
        mass = _PRIOR * np.exp(np.clip(evidence - evidence.max(), -5, 0))
        return mass / mass.sum()

    def _learn(self, turn, history):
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

    def _quote(self, view, history, base):
        actor = view.player_id
        players = {p.player_id: p for p in view.players}
        partners = list(view.context.eligible_partners)
        samples = {s: _public_hands(view, s) for s in partners}
        samples = {s: h for s, h in samples.items() if len(h)}
        if not samples:
            return base
        alternatives = _alternatives(view, base, samples, history)
        if not alternatives:
            return base
        own = _Purchases(view, actor)
        hand = np.asarray(view.hand)
        # Use cheap purchase and supply tests to limit expensive recipient pricing.
        give = np.array([p.give for p in alternatives])
        receive = np.array([p.receive for p in alternatives])
        after = hand - give + receive
        allowed = np.zeros(len(after))
        for hands in samples.values():
            allowed = np.maximum(
                allowed, (hands[None, :, :] >= receive[:, None, :]).all(axis=-1).mean(axis=1)
            )
        ports = [
            hand - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"
        ]
        outside_hands = np.asarray([hand, *ports])
        rough_gain = own.evaluate(after) - own.evaluate(outside_hands).max()
        preliminary = allowed * (rough_gain + 0.12 * (receive.sum(1) - give.sum(1)))
        shortlist = np.argsort(-preliminary, kind="stable")[:8]
        options = [alternatives[i] for i in shortlist if preliminary[i] > 0.015]
        if not options:
            return base
        if base is not None:
            options.insert(0, _Terms(base.give, base.receive))
        give = np.array([p.give for p in options])
        receive = np.array([p.receive for p in options])
        after = hand - give + receive
        home_economy = LocalEconomy(view, actor, hand)
        home_delta = _value(home_economy, after) - _value(home_economy, outside_hands).max()
        rough_gain = own.evaluate(after) - own.evaluate(outside_hands).max()
        interest = 0.65 * rough_gain + 1.5 * home_delta + 0.13 * (receive.sum(1) - give.sum(1))
        odds = np.zeros((len(options), len(partners)))
        utility = np.zeros_like(odds)
        expert = np.zeros((*odds.shape, len(_PRIOR)))
        for j, seat in enumerate(partners):
            hands = samples.get(seat)
            if hands is None:
                continue
            ready = (hands[None, :, :] >= receive[:, None, :]).all(axis=2)
            projection = np.maximum(0, hands[None, :, :] + (give - receive)[:, None, :])
            seller = LocalEconomy(view, seat, hands[0])
            benefit = _value(seller, projection) - _value(seller, hands)
            # This mirrors the structure of V9's publicly documented incoming rule.
            # Own actual gain approximates what a seller can estimate about the buyer.
            delta = players[actor].victory_points - players[seat].victory_points
            weight = float(np.clip(exp(0.35 * delta) / 3, 0.12, 1))
            flexible = 1 / (
                1 + np.exp(np.clip(-18 * (benefit - weight * home_delta[:, None]), -45, 45))
            )
            direct, _, _ = _partner_values(view, seat, hands, give, receive, rough_gain)
            expert[:, j, :] = np.stack(
                ((ready * flexible).mean(axis=1), direct, 0.03 * ready.mean(axis=1)), axis=-1
            )
            odds[:, j] = expert[:, j, :] @ self._weights(seat)
            aid = (ready * flexible * np.maximum(0, benefit)).sum(axis=1) / np.maximum(
                1.0e-8, (ready * flexible).sum(axis=1)
            )
            utility[:, j] = interest - float(np.clip(exp(-0.35 * delta) / 3, 0.12, 1)) * 2 * aid
            sell_purchases = _Purchases(view, seat)
            winning = ready & sell_purchases.can_win(projection) & ~sell_purchases.can_win(hands)
            odds[winning.any(axis=1), j] = 0
            for i, terms in enumerate(options):
                key = (seat, terms.give, terms.receive)
                if key in history.attempted or key in history.declined:
                    odds[i, j] = 0
        best, record = base, None
        baseline_score = 0.0
        best_score = 0.06
        for i, terms in enumerate(options):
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
                baseline_score = max(0.0, ev)
                best_score = baseline_score + 0.045
                best = base
                record = i
                continue
            # One failure can revert to the direct terms, but costs an offer window
            # and carries correlated supply/refusal risk.
            score = ev + (1 - fill) * baseline_score * 0.65
            if score > best_score:
                best_score, record = score, i
                best = QuoteRequest(tuple(partners[j] for j in order), terms.give, terms.receive)
        if record is not None:
            predictions = {seat: expert[record, j] for j, seat in enumerate(partners)}
            self._last = (
                view.context.turn_number,
                best,
                predictions,
                {t.offer_id for t in history.settled},
            )
        return best

    def propose_quote(self, view, history):
        ctx = view.context
        self._learn(ctx.turn_number, history)
        base = super().propose_quote(view, history)
        if (
            history.remaining < 2
            or self._probe_turn == ctx.turn_number
            or not any(view.hand)
            or ctx.kind not in ("PLAY_TURN", "TURN")
            or not ctx.has_rolled
            or ctx.free_roads
            or ctx.discard_remaining
            or ctx.offer is not None
            or not ctx.eligible_partners
            or ctx.actor != ctx.turn_owner
            or ctx.actor != view.player_id
            or Action("END_TURN") not in view.legal_actions
        ):
            return base
        if base is None and self._has_finish(view):
            return None
        choice = self._quote(view, history, base)
        if choice != base:
            self._probe_turn = ctx.turn_number
            self.research_changes[
                "premium_in_place_of_direct" if base else "new_two_card_sale"
            ] += 1
        return choice
