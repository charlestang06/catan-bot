"""Compare shortlisted retained hands at the discarding seat's next purchase opportunity."""

from __future__ import annotations

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action
from ..incoming_trade_risk import point_build_options
from ..settlement_sites import connectable_road_edges
from .v9_neural_value import NeuralEconomy, inventory_values
from .v9_robber import _buy, _income_by_tile, _worlds


def _next_purchase(view, finalists):
    """Project resources through 0–3 rolls, sharing dice and robber locations across hands."""
    turns = (view.player_id - view.context.turn_owner) % len(view.players)
    dice, ranks = _worlds()
    worlds = dice.shape[0] if turns else 1
    hands = np.broadcast_to(finalists[:, None, :], (len(finalists), worlds, 5)).copy()
    bank = None
    if view.bank is not None:
        # Each finalist returns a different set of cards to the public supply.
        bank = np.asarray(view.bank) + np.asarray(view.hand) - hands
    if not turns:
        return hands, bank

    # The current seven must displace the robber. Sample an alternative tile
    # uniformly for each world, then displace it again on subsequent sevens.
    tiles = _income_by_tile(view)
    numbers = np.array([tile.number for tile in view.board.tiles])
    income = np.zeros((13, *tiles.shape[1:]), dtype=int)
    np.add.at(income, numbers, tiles)
    blocked = np.full(worlds, view.robber_tile)
    for step in range(turns):
        if len(tiles) > 1:
            move = np.ones(worlds, bool) if step == 0 else dice[:, step - 1] == 7
            choice = (ranks[step] * (len(tiles) - 1)).astype(int)
            blocked = np.where(move, choice + (choice >= blocked), blocked)
        roll = dice[:, step]
        payout = income[roll] - (roll == numbers[blocked])[:, None, None] * tiles[blocked]
        own = payout[:, view.player_id]
        if bank is not None:
            demand = payout.sum(axis=1)
            supplied = demand <= bank
            bank -= supplied * demand
            hands += supplied * own
        else:
            hands += own

        # A second seven before this seat acts can force another discard. Use
        # a cheap, roughly proportional split for this nested decision.
        count = hands.sum(axis=-1)
        exposed = (count > view.rules.robber_discard_threshold) & (roll == 7)
        if exposed.any():
            pile = hands[exposed]
            loss = pile // 2
            extra = count[exposed] // 2 - loss.sum(axis=-1)
            odd_first = np.argsort(-(pile % 2), axis=-1, kind="stable")
            for i in range(extra.max()):
                rows = np.flatnonzero(extra > i)
                loss[rows, odd_first[rows, i]] += 1
            hands[exposed] -= loss
            if bank is not None:
                bank[exposed] += loss
    return hands, bank


def _purchases(view, economy):
    yield from ((kind, state) for (kind, _), state in economy.options.items())
    if not economy.player.roads_left:
        return
    # Road targets with identical economic features give identical V9 values.
    seen = set()
    for edge in connectable_road_edges(view.board, view.buildings, view.roads, view.player_id):
        state = economy.road(Action("BUILD_ROAD", target=edge))
        key = (state.length, state.road_award, bool(state.sites))
        if key not in seen:
            seen.add(key)
            yield "BUILD_ROAD", state


def winning_costs(view):
    """Direct purchases that can win, including a settlement that transfers longest road."""
    needed = view.rules.victory_points - view.own_victory_points
    if not 1 <= needed <= 3:
        return ()
    return tuple(cost for cost, gain in point_build_options(view, view.player_id) if gain >= needed)


def rerank_finalists(view, finalists, scores, *, economy=None):
    """Prefer a proven win this turn, then projected finishes and mean best attainable V9 value.

    Each world can hold or make one public-board purchase with any affordable
    maritime exchanges. Rival actions, steals and development draws are unmodeled.
    """
    if economy is None:
        economy = NeuralEconomy(view, view.player_id, view.hand)
    hands, banks = _next_purchase(view, finalists)
    count, worlds = hands.shape[:2]
    flat = hands.reshape(-1, 5)
    bank = None if banks is None else banks.reshape(-1, 5)
    values = scores.copy() if worlds == 1 else inventory_values(economy.root, flat)
    finish = np.zeros(len(flat), bool)
    wins = winning_costs(view)
    guaranteed = np.zeros(count, bool)
    bank_floor = None
    if view.player_id == view.context.turn_owner and bank is None and wins:
        # Unknown bank stock is sufficient for a forecast. A guaranteed win
        # needs stock accounted for by public totals or by our own discards.
        rival_cards = sum(p.resource_count for p in view.players if p.player_id != view.player_id)
        hand = np.asarray(view.hand)
        before_discard = np.maximum(0, np.asarray(view.rules.bank_resources) - hand - rival_cards)
        bank_floor = before_discard + hand - finalists
    payments = {}
    for kind, state in _purchases(view, economy):
        cost = PUBLIC_BUILD_COSTS[kind]
        if cost not in payments:
            payments[cost] = _buy(flat, cost, economy.root.ratios, bank)
        feasible, remaining = payments[cost]
        if feasible.any():
            if cost in wins:
                finish |= feasible
                if bank_floor is not None:
                    guaranteed |= feasible & (flat + bank_floor >= cost).all(axis=1)
            values[feasible] = np.maximum(
                values[feasible], inventory_values(state, remaining[feasible])
            )
    win_counts = finish.reshape(count, worlds).sum(axis=1)
    means = values.reshape(count, worlds).mean(axis=1)
    return max(range(count), key=lambda i: (guaranteed[i], win_counts[i], means[i], scores[i]))
