"""An experimental four-seat race evaluator for domestic offers and replies.

The adapter retains responsibility for legality and the single offer opportunity.
All valuations consume an actor observation. The calibrated quantity to test in
games is the resulting choice; the race shares here are heuristic estimates.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from math import exp

import numpy as np

from ..contracts import ZERO, Observation, TradeOffer
from ..incoming_trade_risk import (
    point_build_options,
    possible_trade_hands,
    protect_against_winning_trade,
)
from ..public_round_forecast import DICE_WEIGHTS, _public_roll_demands
from ..trades import validate_trade_offer
from .exact_trade import spend_options
from .goal_trade import _UNIT_CARDS
from .immediate_turn_win import immediate_win_action
from .opening_portfolios import _port_ratios
from .policy import V9PlannerBase
from .priced_trade import _prices
from .road_building_finish import find_road_building_finish


@dataclass(frozen=True)
class TradeQuote:
    partner: int
    fundable: float
    acceptance: float
    focal_delta: float
    partner_delta: float
    expected_delta: float
    strict_acceptance: float
    flexible_acceptance: float


def _current_accept_action(view):
    offer = view.context.offer
    if offer is None or not validate_trade_offer(offer, view, view.context):
        return None
    return next(
        (
            action
            for action in view.legal_actions
            if action.kind == "ACCEPT_TRADE" and action.offer_id in (None, offer.offer_id)
        ),
        None,
    )


def _sample_hands(view, player, required=ZERO):
    belief = next((b for b in view.beliefs if b.player_id == player), None)
    if belief is not None and belief.lower == belief.upper:
        return [belief.lower] if all(h >= r for h, r in zip(belief.lower, required)) else []
    hands = possible_trade_hands(view, player, required)
    count = min(8, len(hands))
    return [hands[(2 * i + 1) * len(hands) // (2 * count)] for i in range(count)]


class _Economy:
    """Compare holding, bank financing and potential purchases before/after a deal."""

    def __init__(self, view, player):
        seat = player.player_id
        own = seat == view.player_id
        options = spend_options(view if own else replace(view, player_id=seat, legal_actions=()))
        awards = dict(point_build_options(view, seat)) if player.longest_road >= 4 else {}
        target = view.rules.victory_points
        vp = view.own_victory_points if own else player.victory_points
        growth = max(0.0, 1.0 - vp / target)
        knight_gap = (
            max((p.played_knights for p in view.players if p.player_id != seat), default=0)
            - player.played_knights
        )
        values = {
            "BUILD_CITY": 1.0 + 0.85 * growth,
            "BUILD_SETTLEMENT": 1.0 + 0.70 * growth,
            "BUY_DEVELOPMENT_CARD": 0.62 + 0.15 * (knight_gap <= 1),
            "BUILD_ROAD": 0.28 + 0.12 * growth,
        }
        self.costs = np.asarray(list(options.values()), dtype=np.int16).reshape(-1, 5)
        self.rewards = np.asarray(
            [
                max(values[kind], awards.get(cost, 0))
                + (
                    4.0
                    if vp + awards.get(cost, int(kind in ("BUILD_CITY", "BUILD_SETTLEMENT")))
                    >= target
                    else 0.0
                )
                for kind, cost in options.items()
            ]
        )
        self.ratios = np.array(_port_ratios(view, seat))
        self.bank = np.asarray(view.bank) if view.bank is not None else None
        self.active = seat == view.context.turn_owner
        demands = _public_roll_demands(view.board, view.buildings, view.robber_tile, seat)
        distribution = Counter()
        for (total, gain), weight in zip(demands, DICE_WEIGHTS):
            available = tuple(
                n if self.bank is None or self.bank[i] >= total[i] else 0
                for i, n in enumerate(gain)
            )
            distribution[available] += weight
        self.rolls = np.asarray(list(distribution), dtype=np.int16)
        self.weights = np.asarray(list(distribution.values())) / 36

    def evaluate(self, hands):
        """One-roll competitive purchasing power, with saving and ports as outside options."""
        hands = np.asarray(hands, dtype=np.int16)
        shape = hands.shape[:-1]
        flat = hands.reshape(-1, 5)
        outcomes = np.concatenate((flat[:, None, :], flat[:, None, :] + self.rolls), axis=1)
        # Excess cards retain bank value, with diminishing returns and seven exposure.
        value = np.minimum(outcomes, 3).sum(-1) * 0.12 + np.maximum(outcomes - 3, 0).sum(-1) * 0.045
        if len(self.costs):
            differences = outcomes[:, :, None, :] - self.costs
            needs = np.maximum(-differences, 0)
            missing = needs.sum(-1)
            credits = (np.maximum(differences, 0) // self.ratios).sum(-1)
            if self.bank is not None:
                credits = np.minimum(credits, np.minimum(needs, self.bank).sum(-1))
            bought = np.minimum(missing, credits)
            remaining = missing - bought
            line = self.rewards * (0.54**remaining) - 0.22 * bought
            value += np.maximum(0.0, line.max(-1))
        now_weight = 0.82 if self.active else 0.28
        result = now_weight * value[:, 0] + (1.0 - now_weight) * (value[:, 1:] @ self.weights)
        return result.reshape(shape)


def _race_weights(view):
    # Evidence about the whole table matters: aiding a distant rival costs less
    # win equity when a third player holds a commanding lead.
    weights = {}
    for p in view.players:
        score = (
            view.own_victory_points
            if p.player_id == view.player_id
            else p.victory_points + 0.20 * p.development_count
        )
        weights[p.player_id] = exp(0.72 * score)
    total = sum(weights.values())
    return {p: weight / total for p, weight in weights.items()}


def _deltas(own_share, rival_share, own_gain, rival_gain):
    own = own_share * np.exp(0.72 * own_gain)
    rival = rival_share * np.exp(0.72 * rival_gain)
    total = 1.0 - own_share - rival_share + own + rival
    return own / total - own_share, rival / total - rival_share


def _received_mask(hands, pay, get, costs):
    if not len(costs):
        return np.zeros(hands.shape[:-1], dtype=bool)
    slack = hands[:, :, None, :] - costs
    need_matches = (np.maximum(-slack, 0) == get[:, :, None, :]).all(-1)
    spare_payment = (np.maximum(slack, 0) >= pay[:, :, None, :]).all(-1)
    return (need_matches & spare_payment).any(-1)


class TradeMixin:
    """Use the same seat-relative trade value on both sides of each exchange."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trade_identity = "v9-one-roll-race-market"
        self.trade_counts = Counter()
        self.trade_quote = None
        self._reply_prior = {}
        self._pending_proposal = None

    def observe_trade_reply(self, quote_version, quote_turn, recipient, *, accepted):
        """Consume one explicit reply to this seat's still-pending, directed quote."""
        pending = self._pending_proposal
        if pending is None:
            return False
        version, turn, quote = pending
        if (quote_version, quote_turn, recipient) != (version, turn, quote.partner):
            return False
        strict = self._reply_prior.get(recipient, 0.60)
        a, b = quote.strict_acceptance, quote.flexible_acceptance
        if not accepted:
            a, b = 1 - a, 1 - b
        # A small lapse rate preserves adaptability after unexpected replies.
        a, b = 0.03 + 0.94 * a, 0.03 + 0.94 * b
        updated = strict * a / (strict * a + (1 - strict) * b)
        self._reply_prior[recipient] = min(0.95, max(0.05, updated))
        self.trade_counts["observed_replies"] += 1
        self._pending_proposal = None
        return True

    def _observe_reply(self, view):
        pending = self._pending_proposal
        if pending is None:
            return
        version, turn, quote = pending
        # A submitted simulator offer and its reply use consecutive versions.
        for event in reversed(view.events):
            if event.sequence < version + 2:
                break
            if event.sequence != version + 2 or event.actor != quote.partner:
                continue
            if event.kind not in ("DOMESTIC_TRADE", "REJECT_TRADE"):
                continue
            self.observe_trade_reply(
                version, turn, event.actor, accepted=event.kind == "DOMESTIC_TRADE"
            )
            break
        if view.context.turn_number != turn:
            self._pending_proposal = None

    def act(self, view: Observation):
        self._observe_reply(view)
        if view.context.kind != "TRADE_RESPONSE":
            return super().act(view)
        self.trade_counts["responses"] += 1
        reject = next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        accept = _current_accept_action(view)
        offer = view.context.offer
        self.trade_quote = None
        if accept is None:
            return reject
        if protect_against_winning_trade(view, accept).kind == "REJECT_TRADE":
            self.trade_counts["certain_win_veto"] += 1
            return reject
        actor, other = view.player_id, offer.proposer
        hands = _sample_hands(view, other, required=offer.give)
        if not hands:
            return reject
        players = {p.player_id: p for p in view.players}
        own, rival = _Economy(view, players[actor]), _Economy(view, players[other])
        ours = np.asarray(view.hand)
        theirs = np.array(hands)
        change = np.asarray(offer.give) - offer.receive
        own_gain = own.evaluate(ours + change) - own.evaluate(ours)
        rival_gain = rival.evaluate(theirs - change) - rival.evaluate(theirs)
        shares = _race_weights(view)
        gain, harm = _deltas(shares[actor], shares[other], own_gain, rival_gain)
        delta = float(gain.mean())
        self.trade_quote = TradeQuote(other, 1.0, 1.0, delta, float(harm.mean()), delta, 0.0, 0.0)
        if delta > 0.001:
            self.trade_counts["accepted"] += 1
            if sum(offer.give) >= 3:
                self.trade_counts["accepted_bundles"] += 1
            return accept
        return reject

    def propose(self, view: Observation):
        self._observe_reply(view)
        ctx = view.context
        if (
            ctx.kind not in ("PLAY_TURN", "TURN")
            or ctx.actor != ctx.turn_owner
            or ctx.actor != view.player_id
            or not ctx.has_rolled
            or ctx.offer
            or ctx.free_roads
            or ctx.discard_remaining
            or not ctx.eligible_partners
            or sum(view.hand) == 0
            or not any(a.kind == "END_TURN" for a in view.legal_actions)
        ):
            return None
        self.trade_counts["proposal_decisions"] += 1
        self.trade_quote = None
        players = {p.player_id: p for p in view.players}
        actor = view.player_id
        own = _Economy(view, players[actor])
        terms = [
            (price, card)
            for price in _prices(view.hand)
            for card in _UNIT_CARDS
            if not any(g and r for g, r in zip(price, card))
        ]
        if not terms:
            return None
        give = np.array([term[0] for term in terms])
        get = np.array([term[1] for term in terms])
        own_gain = own.evaluate(view.hand + get - give) - own.evaluate(view.hand)
        # Carry a few choices for each requested resource to the partner model.
        candidates = []
        for card in _UNIT_CARDS:
            indices = np.where((get == card).all(-1) & (own_gain > 0.015))[0]
            candidates.extend(sorted(indices, key=lambda i: -own_gain[i])[:3])
        if not candidates:
            return None
        if (
            immediate_win_action(view) is not None
            or self._finisher.pending_proof(view) is not None
            or self._finisher.has_winning_route(view)
            or (self._road_building_finish and find_road_building_finish(view))
        ):
            self.trade_counts["protected_finish"] += 1
            return None
        shares = _race_weights(view)
        give, get = give[candidates, None, :], get[candidates, None, :]
        own_gain = own_gain[candidates, None]
        best, selected = 0.001, None
        for other in ctx.eligible_partners:
            samples = _sample_hands(view, other)
            if not samples:
                continue
            hands = np.array(samples)[None, :, :]
            fundable = (hands >= get).all(-1)
            if not fundable.any():
                continue
            rival = _Economy(view, players[other])
            after = np.maximum(hands - get + give, 0)
            rival_gain = rival.evaluate(after) - rival.evaluate(hands)
            our_delta, their_delta = _deltas(shares[actor], shares[other], own_gain, rival_gain)
            strict = (
                fundable
                & _received_mask(hands, get, give, rival.costs)
                & (players[other].victory_points >= players[actor].victory_points)
            )
            flexible = fundable / (1.0 + np.exp(np.clip(0.30 - 60.0 * their_delta, -40, 40)))
            prior = self._reply_prior.get(other, 0.60)
            chance = prior * strict + (1 - prior) * flexible
            expected = (chance * our_delta).mean(axis=1)
            k = int(np.argmax(expected))
            if expected[k] <= best:
                continue
            best = float(expected[k])
            pay, collect = terms[candidates[k]]
            selected = TradeOffer(f"v9-{actor}-{ctx.version}", actor, other, pay, collect)
            probability = float(chance[k].mean())
            self.trade_quote = TradeQuote(
                other,
                float(fundable[k].mean()),
                probability,
                best / probability,
                float((chance[k] * their_delta[k]).mean() / probability),
                best,
                float(strict[k].mean()),
                float(flexible[k].mean()),
            )
        if selected is not None:
            self.trade_counts["proposed"] += 1
            self._pending_proposal = (ctx.version, ctx.turn_number, self.trade_quote)
        return selected


class TradePolicy(TradeMixin, V9PlannerBase):
    """Frozen v8 planner with experimental bargaining."""
