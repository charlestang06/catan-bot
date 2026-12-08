"""Terminal-credit policy over actor-visible infrastructure, inventories and production."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from importlib.resources import files

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Road
from ..incoming_trade_risk import protect_against_winning_trade
from ..settlement_sites import connected_settlement_sites
from .exact_trade import development_purchase_available
from .immediate_turn_win import immediate_win_action
from .road_building_finish import find_road_building_finish
from .road_plan_value import board_production, maritime_ratios
from .v9_trade import TradePolicy, _current_accept_action

NAMES = (
    "points",
    "held_development",
    "knights",
    "army",
    "road_award",
    "road_length",
    "settlement_available",
    "unupgraded_sites",
    "cities",
    "hand_total",
    "hand_over_seven",
    *("stock_" + r for r in RESOURCES),
    *("income_" + r for r in RESOURCES),
    "road_income",
    "settle_income",
    "dev_income",
    "city_income",
    "port_income",
    "settle_stock",
    "dev_stock",
    "city_stock",
    "road_stock",
)
INTERACTIONS = (0, 1, 2, 5, 6, 7, 8, 9, 21, 22, 23, 24, 25)
COLUMNS = NAMES + tuple("late_" + NAMES[i] for i in INTERACTIONS)
_DEVELOPMENT_RECIPE_COLUMNS = tuple(
    i for i, name in enumerate(COLUMNS)
    if name in ("dev_income", "dev_stock", "late_dev_income", "late_dev_stock")
)
ECONOMIC = ("BUILD_CITY", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD", "BUILD_ROAD")
COST = {k: np.asarray(PUBLIC_BUILD_COSTS[k]) for k in ECONOMIC}


def features(
    points,
    cards,
    knights,
    army,
    road_award,
    length,
    site,
    settlements,
    cities,
    hand,
    income,
    ratios,
    turn,
    *,
    development_available=True,
):
    """Support one state or a batch. Production is expected cards per die roll."""
    h = np.moveaxis(np.asarray(hand), -1, 0)
    p = np.moveaxis(np.asarray(income), -1, 0)
    w, b, s, g, o = p
    hw, hb, hs, hg, ho = h
    raw = (
        points,
        cards,
        np.minimum(knights, 3),
        army,
        road_award,
        np.minimum(length, 9),
        site,
        settlements,
        cities,
        np.minimum(h.sum(0), 8),
        np.maximum(0, h.sum(0) - 7),
        *np.minimum(h, 4),
        *p,
        np.minimum(w, b),
        np.minimum.reduce([w, b, s, g]),
        np.minimum.reduce([s, g, o]),
        np.minimum(g / 2, o / 3),
        (np.asarray(income) / np.asarray(ratios)).sum(-1),
        np.minimum.reduce([hw, hb, hs, hg, np.ones_like(hw)]),
        np.minimum.reduce([hs, hg, ho, np.ones_like(hw)]),
        np.minimum.reduce([hg / 2, ho / 3, np.ones_like(hw)]),
        np.minimum.reduce([hw, hb, np.ones_like(hw)]),
    )
    phase = np.clip((np.asarray(turn) - 12) / 65, 0, 1)
    row = np.stack((*raw, *(raw[i] * phase for i in INTERACTIONS)), axis=-1)
    if not development_available:
        # Held cards and general resource value still matter after the deck runs out.
        row[..., _DEVELOPMENT_RECIPE_COLUMNS] = 0
    return row


@lru_cache(maxsize=1)
def model():
    fit = json.loads(files(__package__).joinpath("v9_learned_weights.json").read_text())
    if tuple(fit["columns"]) != COLUMNS or fit["schema"] != "terminal-choice/1":
        raise ValueError("incompatible terminal value weights")
    return np.asarray(fit["weights"])


@dataclass(frozen=True)
class Inventory:
    points: float
    cards: float
    knights: int
    army: bool
    road_award: bool
    length: int
    sites: tuple
    homes: tuple
    cities: int
    hand: np.ndarray
    income: np.ndarray
    ratios: np.ndarray
    turn: int
    development_available: bool = True

    def value(self, hand=None):
        cards = self.hand if hand is None else hand
        row = features(
            self.points,
            self.cards,
            self.knights,
            self.army,
            self.road_award,
            self.length,
            bool(self.sites),
            len(self.homes),
            self.cities,
            cards,
            self.income,
            self.ratios,
            self.turn,
            development_available=self.development_available,
        )
        return self.score(row)

    @staticmethod
    def score(design):
        return float(design @ model())


def inventory_features(state, hands):
    """Encode a batch of alternative hands on one V9 inventory, preserving leading axes."""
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
    return features(
        *cols,
        hands,
        np.broadcast_to(state.income, hands.shape),
        state.ratios,
        state.turn,
        development_available=state.development_available,
    )


class LocalEconomy:
    """Price an immediate purchase or a bank/market-funded purchase on the same board."""

    inventory_type = Inventory

    def __init__(self, view, seat, hand):
        self.view, self.seat = view, seat
        self.player = next(p for p in view.players if p.player_id == seat)
        owned = [b for b in view.buildings if b.owner == seat]
        board = board_production(view.board)
        self.edges = board.edges_by_neighbor
        self.ports = board.ports
        self.pips = board.pips / 36
        # The archived format represents current unblocked income. The robber can
        # move, so a new site's permanent yield is priced with its nominal pips.
        blocked = view.board.tiles[view.robber_tile]
        income = sum((self.pips[b.vertex] * b.level for b in owned), start=np.zeros(5))
        if blocked.number:
            loss = sum(b.level for b in owned if b.vertex in view.board.tile_vertices[blocked.id])
            income[RESOURCES.index(blocked.resource)] -= loss * (6 - abs(7 - blocked.number)) / 36
        self.owned = tuple(b.vertex for b in owned)
        homes = tuple(b.vertex for b in owned if b.level == 1)
        sites = connected_settlement_sites(view.board, view.buildings, view.roads, seat)
        p = self.player
        self.root = self.inventory_type(
            p.victory_points,
            p.development_count,
            p.played_knights,
            p.has_largest_army,
            p.has_longest_road,
            p.longest_road,
            sites if p.settlements_left else (),
            homes,
            len(owned) - len(homes),
            np.asarray(hand),
            income,
            maritime_ratios(self.ports, self.owned),
            view.context.turn_number,
            development_purchase_available(view),
        )
        self.options = {}
        if p.cities_left:
            for vertex in homes:
                after = replace(
                    self.root,
                    points=self.root.points + 1,
                    homes=tuple(k for k in homes if k != vertex),
                    cities=self.root.cities + 1,
                    income=income + self.pips[vertex],
                )
                self.options[("BUILD_CITY", vertex)] = after
        if p.settlements_left:
            for vertex in sites:
                after = replace(
                    self.root,
                    points=self.root.points + 1,
                    homes=(*homes, vertex),
                    sites=tuple(k for k in sites if k != vertex and k not in self.edges[vertex])
                    if p.settlements_left > 1
                    else (),
                    ratios=maritime_ratios(self.ports, (*self.owned, vertex)),
                    income=income + self.pips[vertex],
                )
                self.options[("BUILD_SETTLEMENT", vertex)] = after
        if self.root.development_available:
            self.options[("BUY_DEVELOPMENT_CARD", None)] = replace(
                self.root,
                cards=self.root.cards + 1,
                development_available=view.development_cards_remaining != 1,
            )

    def price(self, hand, allow_next=True):
        candidates = [self.root.value(hand)]
        if allow_next:
            for (kind, _), after in self.options.items():
                remaining = hand - COST[kind]
                if (remaining >= 0).all():
                    candidates.append(after.value(remaining))
        return max(candidates)

    def road(self, action):
        v, actor = self.view, self.seat
        roads = (*v.roads, Road(action.target, actor))
        sites = connected_settlement_sites(v.board, v.buildings, roads, actor)
        from .race_to_ten import _trail_length

        edges = tuple(v.board.edges[r.edge] for r in roads if r.owner == actor)
        blockers = frozenset(b.vertex for b in v.buildings if b.owner != actor)
        length = _trail_length(edges, blockers)
        rival_length = max(p.longest_road for p in v.players if p.player_id != actor)
        award = length >= 5 and length > rival_length and not self.root.road_award
        return replace(
            self.root,
            sites=sites if self.player.settlements_left else (),
            length=length,
            road_award=self.root.road_award or award,
            points=self.root.points + 2 * award,
        )


class LearnedPolicy(TradePolicy):
    """Use a fitted finish-race value for ordinary purchases, funding, and exchange."""

    economy_type = LocalEconomy

    def __init__(self):
        super().__init__()
        self.identity = "v9-learned-terminal-ranker"
        self.learned_counts = Counter()

    def _safe(self, view):
        return (
            immediate_win_action(view) is not None
            or self._finisher.pending_proof(view) is not None
            or self._finisher.has_winning_route(view)
            or bool(find_road_building_finish(view))
        )

    def act(self, view):
        incumbent = super().act(view)
        ctx = view.context
        if ctx.kind == "TRADE_RESPONSE":
            offer = ctx.offer
            accept = _current_accept_action(view)
            if accept is None or protect_against_winning_trade(view, accept) != accept:
                return incumbent
            buyer = next((b for b in view.beliefs if b.player_id == offer.proposer), None)
            if buyer is None:
                return incumbent
            focal = self.economy_type(view, view.player_id, view.hand)
            our_hand = focal.root.hand
            net = np.asarray(offer.give) - offer.receive
            benefit = focal.price(our_hand + net) - focal.price(our_hand)
            rival = self.economy_type(view, offer.proposer, buyer.expected)
            rival_hand = np.maximum(rival.root.hand, offer.give)
            risk = rival.price(rival_hand - net) - rival.price(rival_hand)
            weight = np.clip(np.exp((rival.root.points - focal.root.points) * 0.35) / 3, 0.12, 1.0)
            if abs(benefit - weight * risk) < 0.035:
                return incumbent
            action = (
                accept
                if benefit > weight * risk
                else next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
            )
            self.learned_counts["trade_changed"] += action != incumbent
            return action
        if (
            ctx.kind != "PLAY_TURN"
            or not ctx.has_rolled
            or ctx.free_roads
            or incumbent.kind not in (*ECONOMIC, "END_TURN", "MARITIME_TRADE")
            or self._safe(view)
        ):
            return incumbent
        economy = self.economy_type(view, view.player_id, view.hand)
        root = economy.root
        candidates = {}
        for action in view.legal_actions:
            kind = action.kind
            if kind == "END_TURN":
                score = root.value()
            elif (kind, action.target) in economy.options:
                score = economy.options[kind, action.target].value(root.hand - COST[kind])
            elif kind == "BUILD_ROAD":
                score = economy.road(action).value(root.hand - COST[kind])
            elif kind == "MARITIME_TRADE":
                score = economy.price(root.hand - action.give + action.receive) - 0.02
            else:
                continue
            candidates[action] = score
        if incumbent not in candidates:
            return incumbent
        best = max(candidates, key=candidates.get)
        self.learned_counts["menus"] += 1
        if candidates[best] <= candidates[incumbent] + 0.10:
            return incumbent
        self.learned_counts["changed"] += 1
        self.learned_counts[best.kind] += 1
        return best
