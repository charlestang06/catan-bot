"""Spend one spare invitation building a hand for the next purchase opportunity."""

from collections import Counter
from itertools import combinations_with_replacement

import numpy as np

from .contracts import Action
from .dynamic_market import QuoteRequest
from .dynamic_trade_policy import DynamicTradePolicy, _public_hands, _Purchases
from .negotiated_pricing import _round
from .planner.v9_robber import _income_by_tile

_UNIT = np.eye(5, dtype=np.int16)
# Across the nine four-roll paths every possible dice combination occurs once.
_ROLLS = (
    np.random.default_rng(817283)
    .permutation([a + b for a in range(1, 7) for b in range(1, 7)])
    .reshape(9, 4)
)
_TERMS = tuple(
    (tuple(map(int, _UNIT[i])), tuple(map(int, _UNIT[list(ask)].sum(0))))
    for n in (1, 2)
    for i in range(5)
    for ask in combinations_with_replacement([j for j in range(5) if j != i], n)
)
_GIVE = np.array([g for g, _ in _TERMS])
_ASK = np.array([a for _, a in _TERMS])


def _production(view):
    """Cumulative public tile output through each player's next roll, with the current robber."""
    yields = _income_by_tile(view)
    yields[view.robber_tile] = 0
    by_roll = np.zeros((13, 4, 5), dtype=np.int16)
    np.add.at(by_roll, [tile.number for tile in view.board.tiles], yields)
    return {s: by_roll[_ROLLS[:, : (s - view.player_id) % 4 or 4], s].sum(axis=1) for s in range(4)}


def _value(economy, hands, income):
    """One-rotation purchase value with port financing, scarce-card reserve and seven exposure."""
    hands = np.asarray(hands)
    future = hands[..., None, :] + income
    now = economy.evaluate(hands)
    next_turn = economy.evaluate(future).mean(-1)
    # Harbor exports provide an alternative way to replace a missing resource.
    mean_income = income.mean(0)
    credits = (mean_income / economy.ratios).sum()
    reserve = (np.minimum(hands, 2) / (1 + mean_income + credits)).sum(-1)
    exposure = np.maximum(future.sum(-1) - 7, 0).mean(-1)
    return 0.45 * now + 0.55 * next_turn + 0.13 * reserve - 0.035 * exposure


def _cycles(give, ask, settled):
    """Selling a previously acquired currency back for one we paid can undo a basket in pieces."""
    return any(
        any(x and y for x, y in zip(give, t.receive, strict=True))
        and any(x and y for x, y in zip(ask, t.give, strict=True))
        for t in settled
    )


def _next_win(economy, hands):
    winning = economy.costs[economy.winning]
    if not len(winning):
        return np.zeros(hands.shape[:-1], dtype=bool)
    balance = hands[..., None, :] - winning
    missing = np.maximum(0, -balance)
    can = (np.maximum(0, balance) // economy.ratios).sum(-1) >= missing.sum(-1)
    if economy.bank is not None:
        can &= (missing <= economy.bank).all(-1)
    return can.any(-1)


class PortfolioMarket(DynamicTradePolicy):
    trade_identity = "v10-portfolio-market"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()
        self._probed_turn = None

    def propose_quote(self, view, history):
        base = super().propose_quote(view, history)
        ctx = view.context
        if base is not None:
            # Save protected direct deals; no attempt may revive a previously attempted price.
            seats = tuple(
                s for s in base.audience if (s, base.give, base.receive) not in history.attempted
            )
            if seats and not _cycles(base.give, base.receive, history.settled):
                return (
                    base if seats == base.audience else QuoteRequest(seats, base.give, base.receive)
                )
        turn = (ctx.turn_number, view.player_id, view.board)
        if (
            history.remaining < 2
            or self._probed_turn == turn
            or ctx.kind not in {"PLAY_TURN", "TURN"}
            or ctx.turn_owner != view.player_id
            or ctx.actor != view.player_id
            or not ctx.has_rolled
            or not any(view.hand)
            or not ctx.eligible_partners
            or ctx.offer is not None
            or ctx.discard_remaining
            or ctx.free_roads
            or Action("END_TURN") not in view.legal_actions
        ):
            return None
        quote = self._quote(view, history)
        if quote is None or self._has_finish(view):
            return None
        self._probed_turn = turn
        self.research_changes[f"portfolio_one_for_{sum(quote.receive)}"] += 1
        return quote

    def _quote(self, view, history):
        actors = {p.player_id: p for p in view.players}
        buyer = view.player_id
        hand = np.array(view.hand)
        partners = []
        hands = {}
        feasible = []
        # Enumerate all 70 disjoint prices and intersect with each public seller support first.
        for seat in view.context.eligible_partners:
            if actors[seat].resource_count == 0:
                continue
            available = _public_hands(view, seat)
            if len(available) > 4:
                available = available[np.linspace(0, len(available) - 1, 4, dtype=int)]
            if not len(available):
                continue
            hands[seat] = available
            partners.append(seat)
            can_pay = (_ASK[:, None, :] <= available).all(-1)
            for i, (give, ask) in enumerate(_TERMS):
                if (
                    (seat, give, ask) in history.declined
                    or (seat, give, ask) in history.attempted
                    or _cycles(give, ask, history.settled)
                ):
                    can_pay[i] = False
            feasible.append(can_pay)
        if not partners:
            return None
        supply = np.maximum.reduce([f.mean(-1) for f in feasible])
        ids = np.flatnonzero((_GIVE <= hand).all(-1) & (supply > 0))
        if not len(ids):
            return None
        production = _production(view)
        economy = _Purchases(view, buyer)
        bank = [hand - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"]
        held = _value(economy, np.array([hand, *bank]), production[buyer]).max()
        delta = _value(economy, hand - _GIVE[ids] + _ASK[ids], production[buyer]) - held
        # Refine six one-card and six two-card terms; preserve both prices when requests compete.
        shortlist = []
        for size in (1, 2):
            eligible = np.flatnonzero((_ASK[ids].sum(1) == size) & (delta > 0))
            ranking = np.argsort(-delta[eligible] * supply[ids[eligible]], kind="stable")
            shortlist.extend(eligible[ranking[:6]])
        if not shortlist:
            return None
        ids, delta = ids[shortlist], delta[shortlist]
        odds = np.zeros((len(ids), len(partners)))
        utility = np.zeros_like(odds)
        for j, seat in enumerate(partners):
            seller = _Purchases(view, seat)
            sampled = hands[seat]
            ready = feasible[j][ids]
            if not ready.any():
                continue
            after = np.maximum(0, sampled + (_GIVE[ids] - _ASK[ids])[:, None, :])
            benefit = _value(seller, after, production[seat]) - _value(
                seller, sampled, production[seat]
            )
            gap = actors[buyer].victory_points - actors[seat].victory_points
            concern = float(np.clip(np.exp(0.35 * gap) / 3, 0.12, 1))
            adverse = float(np.clip(np.exp(-0.35 * gap) / 3, 0.12, 1))
            willing = ready / (
                1 + np.exp(np.clip(-7 * (benefit - concern * delta[:, None]), -40, 40))
            )
            odds[:, j] = willing.mean(-1)
            utility[:, j] = delta - adverse * (np.maximum(0, benefit) * willing).sum(
                -1
            ) / np.maximum(willing.sum(-1), 1.0e-12)
            danger = ready & _next_win(seller, after) & ~_next_win(seller, sampled)
            odds[danger.any(-1), j] = 0
        # The final invitation belongs to V9; scarce invitations carry a larger reservation cost.
        best_score = 0.065 if history.remaining == 2 else 0.036
        best = None
        for i, k in enumerate(ids):
            order = tuple(
                int(j)
                for j in np.argsort(-utility[i], kind="stable")
                if odds[i, j] * utility[i, j] > 0.018
            )
            if not order:
                continue
            _, value, _ = _round(odds[i], utility[i], order, (0.0,) * len(partners))
            value -= 0.012 * len(order)
            if value > best_score:
                best_score = value
                give, ask = _TERMS[k]
                best = QuoteRequest(tuple(partners[j] for j in order), give, ask)
        return best
