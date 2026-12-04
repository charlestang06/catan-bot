"""Forecast the effect of a robber placement and blind steal on four purchase opportunities."""

from __future__ import annotations

from dataclasses import replace
from functools import cache
from math import comb
from random import Random

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES
from ..incoming_trade_risk import point_build_options
from .v9 import V9Policy
from .v9_learned import LocalEconomy, features, model
from .v9_trade import _sample_hands

WORLDS = 36
HORIZON = 8
MIN_GAIN = 0.004
UNIT = np.eye(5, dtype=np.int16)


@cache
def _worlds():
    """Every future roll position covers all 36 dice combinations once, shared by all moves."""
    rng = Random(936110)
    faces = [a + b for a in range(1, 7) for b in range(1, 7)]
    rolls = np.asarray([rng.sample(faces, WORLDS) for _ in range(HORIZON)]).T
    ranks = np.asarray([rng.sample(range(WORLDS), WORLDS) for _ in range(8)])
    return rolls, (ranks + 0.5) / WORLDS


def _hands_and_steals(view, player):
    if player.player_id == view.player_id:
        return np.tile(view.hand, (WORLDS, 1)), np.zeros((WORLDS, 5), dtype=np.int16)
    hands = _sample_hands(view, player.player_id)
    if not hands or any(sum(hand) != player.resource_count for hand in hands):
        return None, None
    _, ranks = _worlds()
    seat = player.player_id
    support = np.asarray(hands)
    belief = next((b for b in view.beliefs if b.player_id == seat), None)
    weights = np.ones(len(support))
    if belief is not None and len(support) > 1:
        distance = ((support - belief.expected) ** 2 / np.maximum(belief.variance, 0.7)).sum(-1)
        weights = np.exp(-0.5 * (distance - distance.min()))
    cuts = weights.cumsum() / weights.sum()
    samples = support[np.searchsorted(cuts, ranks[seat])]
    if not player.resource_count:
        return samples, np.zeros_like(samples)
    draw = (samples.cumsum(-1) <= (ranks[seat + 4] * player.resource_count)[:, None]).sum(-1)
    return samples, UNIT[draw]


def _income_by_tile(view):
    owned = {b.vertex: b for b in view.buildings}
    result = np.zeros((len(view.board.tiles), 4, 5), dtype=np.int16)
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if tile.resource in RESOURCES and tile.number:
            r = RESOURCES.index(tile.resource)
            for vertex in vertices:
                if (building := owned.get(vertex)) is not None:
                    result[tile.id, building.owner, r] += building.level
    return result


def _forecast_income(view, moves, income):
    rolls, _ = _worlds()
    numbers = np.asarray([t.number for t in view.board.tiles])
    by_roll = np.zeros((13, 4, 5), dtype=np.int16)
    np.add.at(by_roll, numbers, income)
    blocked = np.array([a.target for a in moves])
    produced = np.broadcast_to(by_roll[rolls], (len(moves), *by_roll[rolls].shape)).copy()
    # Once a seven moves this robber, its subsequent counterfactual location is common to the arms.
    alive = np.cumsum(rolls == 7, axis=1) == 0
    hits = (rolls[None, :, :] == numbers[blocked, None, None]) & alive[None, :, :]
    produced -= hits[:, :, :, None, None] * income[blocked, None, None, :, :]
    if view.bank is not None:
        # The pinned native engine withholds a resource from all claimants on a shortage.
        bank = np.broadcast_to(view.bank, (*produced.shape[:2], 5)).copy()
        for i in range(HORIZON):
            payout = produced[:, :, i]
            demand = payout.sum(axis=2)
            payout *= (demand <= bank)[:, :, None, :]
            bank -= payout.sum(axis=2)
    return np.concatenate((np.zeros_like(produced[:, :, :1]), produced.cumsum(axis=2)), axis=2)


def _score_inventory(state, hands):
    """Use the archived four-seat terminal logit on entire alternative-hand batches."""
    shape = hands.shape[:-1]
    scalars = (
        state.points,
        state.cards,
        state.knights,
        state.army,
        state.road_award,
        state.length,
        bool(state.sites),
        len(state.homes),
        state.cities,
    )
    cols = [np.broadcast_to(x, shape) for x in scalars]
    coded = features(
        *cols,
        hands,
        np.broadcast_to(state.income, hands.shape),
        state.ratios,
        state.turn,
        development_available=state.development_available,
    )
    return coded @ model()


def _buy(hands, cost, ratios, bank):
    residual = hands - cost
    missing = np.maximum(-residual, 0)
    left = np.maximum(residual, 0)
    need = missing.sum(-1)
    can = (left // ratios).sum(-1) >= need
    if bank is not None:
        can &= (missing <= bank).all(-1)
    # Reserve the recipe first; spend the best port, then the largest surplus.
    # A four-resource recipe needs at most four exchanges; unavailable rows remain masked.
    for step in range(int(need[can].max(initial=0))):
        credits = left // ratios
        choice = np.argmax(np.where(credits > 0, 32 * (5 - ratios) + left, -1), axis=-1)
        payment = UNIT[choice] * ratios
        left -= payment * (can & (need > step))[..., None]
    return can, left


def _hidden_finish(view, seat, public_points, addition, draw=False):
    missing = view.rules.victory_points - public_points - addition
    own = seat == view.player_id
    known = view.development[DEVELOPMENT_CARDS.index("VICTORY_POINT")]
    vps = view.rules.development_cards[4] - known
    unknown = (
        sum(view.rules.development_cards)
        - sum(view.development)
        - sum(p.played_knights for p in view.players)
    )
    held = 0 if own else next(p.development_count for p in view.players if p.player_id == seat)
    missing -= known if own else 0
    if missing <= 0:
        return 1.0
    if missing > held + draw or not 0 <= held + draw <= unknown or not 0 <= vps <= unknown:
        return 0.0
    # A blind development draw and a rival's already-held cards are exchangeable
    # among publicly unaccounted cards. Only our own hidden points are known.
    n = held + int(draw)
    valid = range(max(missing, n - (unknown - vps)), min(n, vps) + 1)
    return sum(comb(vps, k) * comb(unknown - vps, n - k) for k in valid) / comb(unknown, n)


class _SeatValue:
    def __init__(self, view, player, nominal_income):
        self.view = view
        self.seat = player.player_id
        economy = LocalEconomy(view, self.seat, np.zeros(5))
        if player.longest_road >= 4 and not player.has_longest_road:
            road = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
            if dict(point_build_options(view, self.seat)).get(road, 0) >= 2:
                economy.options["BUILD_ROAD", None] = replace(
                    economy.root,
                    points=economy.root.points + 2,
                    road_award=True,
                    length=economy.root.length + 1,
                )
        self.state = replace(economy.root, income=nominal_income)
        self.options = {}
        empty = np.zeros(5)
        for (kind, _), state in economy.options.items():
            restored = replace(state, income=state.income + nominal_income - economy.root.income)
            if kind not in self.options or restored.value(empty) > self.options[kind].value(empty):
                self.options[kind] = restored
        self.finish = {
            kind: _hidden_finish(
                view,
                self.seat,
                player.victory_points,
                state.points - player.victory_points,
                draw=kind == "BUY_DEVELOPMENT_CARD",
            )
            for kind, state in self.options.items()
        }

    def values(self, hands):
        value = _score_inventory(self.state, hands)
        chance = np.zeros_like(value)
        ratios = self.state.ratios.astype(int)
        for kind, after in self.options.items():
            can, left = _buy(hands, PUBLIC_BUILD_COSTS[kind], ratios, self.view.bank)
            if not can.any():
                continue
            value = np.maximum(value, np.where(can, _score_inventory(after, left), -np.inf))
            if self.finish[kind]:
                chance = np.maximum(chance, can * self.finish[kind])
        return value, chance


def robber_values(view):
    """Estimated focal finish shares for original legal tile/victim pairs in one public menu."""
    moves = tuple(view.legal_actions)
    if (
        view.context.kind != "MOVE_ROBBER"
        or view.context.actor != view.player_id
        or len(moves) < 2
        or {p.player_id for p in view.players} != set(range(4))
        or any(
            a.kind != "MOVE_ROBBER"
            or a.target is None
            or not 0 <= a.target < len(view.board.tiles)
            or a.partner not in (None, 0, 1, 2, 3)
            or a.partner == view.player_id
            for a in moves
        )
    ):
        return {}
    stock = {}
    steals = {None: np.zeros((WORLDS, 5), dtype=np.int16)}
    for player in view.players:
        hand, steal = _hands_and_steals(view, player)
        if hand is None:
            return {}
        stock[player.player_id] = hand
        steals[player.player_id] = steal
    actor = view.player_id
    cards = np.stack([steals[a.partner] for a in moves])
    partners = np.asarray([a.partner if a.partner is not None else -1 for a in moves])
    income = _income_by_tile(view)
    nominal = sum(
        income[t.id] * ((6 - abs(7 - t.number)) / 36) for t in view.board.tiles if t.number
    )
    forecast = _forecast_income(view, moves, income)
    choices = sorted(view.players, key=lambda p: (p.player_id - actor) % 4)
    logits, finishes = [], []
    for offset, player in enumerate(choices):
        seat = player.player_id
        after = stock[seat] + (cards if offset == 0 else -cards * (partners == seat)[:, None, None])
        first = offset + int(not view.context.has_rolled)
        economy = _SeatValue(view, player, nominal[seat])
        estimates = [economy.values(after + forecast[:, :, t, seat]) for t in (first, first + 4)]
        logits.append(0.62 * estimates[0][0] + 0.38 * estimates[1][0])
        finishes.append(estimates[0][1])
    scores = np.stack(logits)
    probs = np.exp(scores - scores.max(axis=0))
    position = probs[0] / probs.sum(axis=0)
    # A funded win at an earlier seat in the cycle preempts later scores.
    alive = np.prod(1 - np.stack(finishes), axis=0)
    win = (finishes[0] + alive * position).mean(axis=-1)
    return dict(zip(moves, win, strict=True))


class RobberMixin:
    def act(self, view):
        incumbent = super().act(view)
        if incumbent.kind != "MOVE_ROBBER" or len(view.legal_actions) < 2:
            return incumbent
        self.search_counts["robber_menus"] += 1
        values = robber_values(view)
        if incumbent not in values:
            return incumbent
        best = max(values, key=lambda a: (values[a], a is incumbent))
        self.search_counts["robber_compared"] += 1
        if values[best] - values[incumbent] <= MIN_GAIN:
            return incumbent
        self.search_counts["robber_changed"] += 1
        self.search_counts["robber_tile_changed"] += best.target != incumbent.target
        self.search_counts["robber_victim_changed"] += best.partner != incumbent.partner
        return best


class RobberPolicy(RobberMixin, V9Policy):
    def __init__(self):
        super().__init__()
        self.identity = "public-planner-v9+robber-forecast"
