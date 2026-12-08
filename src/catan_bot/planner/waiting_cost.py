"""Public two-turn price of deferring an exact settlement for one blind card."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES, Building, Observation, Road
from ..incoming_trade_risk import possible_trade_hands
from ..settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
    settlement_site_distances,
)
from .immediate_turn_win import _settlement_leaves_own_road_longest
from .public_turn_planner import _context_supported
from .race_to_ten import _trail_length
from .road_award_defense import _hand_bounds
from .road_plan_value import ROLLS, board_production, maritime_ratios

_CARDS = DEVELOPMENT_CARDS
_SITE = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
_CARD = PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"]
_CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
_ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
_DICE = ROLLS[:, :8].tolist()
_CLOSE = 1 / len(_DICE)


@dataclass(frozen=True)
class WaitingCostPrice:
    """VP averaged over now and the next two own-turn ends. Income is counted in cards."""

    target: int
    buy_card: bool
    margin: float
    settle_value: float
    card_value: float
    lost_site_income: tuple[float, ...]
    port_value: float
    recovery_by_two: float
    draw_probabilities: dict[str, float]
    card_type_values: dict[str, float]


def _unseen(view):
    # Public resource changes can emit several rows for one card play.
    plays = Counter(kind for _, kind in {(e.sequence, e.kind) for e in view.events})
    plays["PLAY_KNIGHT"] = sum(p.played_knights for p in view.players)
    counts = [
        total - held - plays["PLAY_" + card]
        for card, total, held in zip(
            _CARDS, view.rules.development_cards, view.development, strict=True
        )
    ]
    # Unidentified rival cards, any plays outside the event window, and the deck
    # form the unseen pool. An old non-knight play cannot be inferred from this view.
    held_by_others = sum(p.development_count for p in view.players if p.player_id != view.player_id)
    if min(counts) < 0 or sum(counts) <= held_by_others:
        return None
    return {card: count / sum(counts) for card, count in zip(_CARDS, counts, strict=True)}


def _pay(hand, bank, cost, ratios):
    """Debit this recipe and any required maritime trades. Failed attempts change nothing."""
    balance = [x - y for x, y in zip(hand, cost, strict=True)]
    deficits = [max(0, -v) for v in balance]
    missing = sum(deficits)
    if missing:
        if any(needed > stock for needed, stock in zip(deficits, bank, strict=True)):
            return False
        if sum(max(0, n) // r for n, r in zip(balance, ratios, strict=True)) < missing:
            return False
        for _ in range(missing):
            donor = min(
                (i for i in range(5) if balance[i] >= ratios[i]),
                key=lambda i: (ratios[i], i in (3, 4), -balance[i], i),
            )
            balance[donor] -= ratios[donor]
    for i in range(5):
        after = max(0, balance[i])
        bank[i] += hand[i] - after
        hand[i] = after
    return True


def _road_card(view, target_buildings, existing_site):
    """Choose one realizable free-road sequence by award first, then a second legal site."""
    seat = view.player_id
    own = next(p for p in view.players if p.player_id == seat)
    if not own.roads_left:
        return (False, existing_site)
    need = max(5, *(p.longest_road + 1 for p in view.players if p.player_id != seat))
    edges = tuple(view.board.edges[r.edge] for r in view.roads if r.owner == seat)
    blockers = frozenset(b.vertex for b in view.buildings if b.owner != seat)
    award_possible = not own.has_longest_road and len(edges) + min(2, own.roads_left) >= need
    if existing_site and not award_possible:
        return (False, True)
    blocked = settlement_exclusion(view.board, target_buildings)
    best = (False, existing_site)
    seen = set()
    for first in connectable_road_edges(view.board, target_buildings, view.roads, seat):
        one = (*view.roads, Road(first, seat))
        seconds = (
            connectable_road_edges(view.board, target_buildings, one, seat)
            if own.roads_left >= 2
            else ()
        )
        for route in ((first,), *((first, second) for second in seconds)):
            key = frozenset(route)
            if key in seen:
                continue
            seen.add(key)
            new_edges = tuple(view.board.edges[e] for e in route)
            award = award_possible and _trail_length((*edges, *new_edges), blockers) >= need
            site = existing_site or any(v not in blocked for e in new_edges for v in e)
            best = max(best, (award, site))
            if best == (award_possible, True):
                return best
    return best


def _production(view, target):
    """Return roll-indexed focal, rival and hypothetical site income for both robber positions."""
    board = board_production(view.board)
    own = [b for b in view.buildings if b.owner == view.player_id]
    own_vertices = {b.vertex for b in own} | {target}
    rival_demand = [
        sum(b.level for b in view.buildings if b.owner != view.player_id and b.vertex in vertices)
        for vertices in view.board.tile_vertices
    ]
    allowed = [
        i
        for i, vertices in enumerate(view.board.tile_vertices)
        if i != view.robber_tile and own_vertices.isdisjoint(vertices)
    ]
    alternate = max(
        allowed,
        key=lambda i: rival_demand[i] * (6 - abs(7 - view.board.tiles[i].number)),
        default=view.robber_tile,
    )
    result = []
    for robber in (view.robber_tile, alternate):
        sites = board.by_site_and_roll.copy()
        tile = view.board.tiles[robber]
        if tile.number:
            sites[
                list(view.board.tile_vertices[robber]), tile.number, RESOURCES.index(tile.resource)
            ] -= 1
        income = np.zeros((4, 13, 5), dtype=int)
        for b in view.buildings:
            income[b.owner] += sites[b.vertex] * b.level
        result.append((income, sites[target]))
    return result


def _rival_deadlines(view, target, production, board):
    """Earliest intervening rival turn funding a directly connected or one-road denial."""
    deadlines = np.full(len(_DICE), 9)
    deny = {target, *board.edges_by_neighbor[target]}
    blocked = settlement_exclusion(view.board, view.buildings)
    for rival in view.players:
        seat = rival.player_id
        if seat == view.player_id:
            continue
        distance = settlement_site_distances(view, seat, blocked)
        roads = min((distance.get(v, 2) for v in deny), default=2)
        if roads > 1:
            continue
        offset = (seat - view.player_id) % 4
        hands = possible_trade_hands(view, seat)
        if not hands:
            deadlines = np.minimum(deadlines, offset)
            continue
        ranks = ((np.arange(len(_DICE)) * 13 + 7 * seat) % len(_DICE) + 0.5) / len(_DICE)
        held = np.asarray(hands)[(ranks * len(hands)).astype(int)]
        income = np.cumsum(production[seat][_DICE], axis=1)
        rates = maritime_ratios(board.ports, (b.vertex for b in view.buildings if b.owner == seat))
        cost = np.asarray(_SITE) + roads * np.asarray(_ROAD)
        for roll in (offset, offset + 4):
            balance = held + income[:, roll - 1] - cost
            can_pay = (np.maximum(balance, 0) // rates).sum(axis=1) >= np.maximum(-balance, 0).sum(
                axis=1
            )
            deadlines = np.where(can_pay, np.minimum(deadlines, roll), deadlines)
    return deadlines.tolist()


class _Position:
    """Immutable information shared by all hypothetical paths at this decision."""

    def __init__(self, view, target):
        self.view = view
        self.own = next(p for p in view.players if p.player_id == view.player_id)
        rivals = [p for p in view.players if p.player_id != view.player_id]
        self.army = max(3, *(r.played_knights + 1 for r in rivals))
        self.cut = not self.own.has_longest_road and _settlement_leaves_own_road_longest(
            view, self.own, rivals, target
        )
        homes = [b.vertex for b in view.buildings if b.owner == view.player_id]
        board = board_production(view.board)
        self.old_rates = maritime_ratios(board.ports, homes).tolist()
        self.new_rates = maritime_ratios(board.ports, (*homes, target)).tolist()
        after = (*view.buildings, Building(target, view.player_id))
        self.second = bool(
            connected_settlement_sites(view.board, after, view.roads, view.player_id)
        )
        self.road_award, self.road_site = _road_card(view, after, self.second)
        self.can_play_roads = bool(
            self.own.roads_left
            and connectable_road_edges(view.board, after, view.roads, view.player_id)
        )
        self.city = bool(self.own.cities_left)
        self.existing_city_site = any(
            b.owner == view.player_id and b.level == 1 for b in view.buildings
        )
        production = _production(view, target)
        self.deadlines = _rival_deadlines(view, target, production[0][0], board)
        self.yields = [
            (
                income[view.player_id].tolist(),
                (income.sum(0) - income[view.player_id]).tolist(),
                site.tolist(),
            )
            for income, site in production
        ]
        if view.bank is not None:
            self.rival_stock = [
                n - b - h
                for n, b, h in zip(view.rules.bank_resources, view.bank, view.hand, strict=True)
            ]
        else:
            estimates = [_hand_bounds(view, r)[1] for r in rivals]
            self.rival_stock = [
                min(n - h, sum(hand[i] for hand in estimates))
                for i, (n, h) in enumerate(zip(view.rules.bank_resources, view.hand, strict=True))
            ]
        self.bank = [
            n - h - r
            for n, h, r in zip(view.rules.bank_resources, view.hand, self.rival_stock, strict=True)
        ]
        names = {
            "KNIGHT": "PLAY_KNIGHT_CARD",
            "YEAR_OF_PLENTY": "PLAY_YEAR_OF_PLENTY",
            "MONOPOLY": "PLAY_MONOPOLY",
            "ROAD_BUILDING": "PLAY_ROAD_BUILDING",
        }
        legal = {a.kind for a in view.legal_actions}
        self.playable = {k for k, action in names.items() if action in legal}


class _Path:
    """One deterministic spending order, one public dice path, one conditional card type."""

    def __init__(self, p, card, card_first):
        self.p = p
        self.hand = list(p.view.hand)
        self.bank = p.bank.copy()
        self.rivals = p.rival_stock.copy()
        self.held = dict(zip(_CARDS, p.view.development, strict=True))
        self.card = card
        self.site = not card_first
        self.bought = 0 if card_first else None
        self.extra = False
        self.roads_played = False
        self.knights = p.own.played_knights
        self.robber_moved = False
        self.played = p.view.context.has_played_development_card
        self.lost = [0] * 5
        self.earned_vp = int(self.site) + 2 * int(self.site and p.cut)
        self.road_award = p.own.has_longest_road or (self.site and p.cut)
        self.army_award = p.own.has_largest_army
        if not _pay(self.hand, self.bank, _CARD if card_first else _SITE, p.old_rates):
            raise ValueError("the starting hand must fund the first purchase")
        if card_first and card == "VICTORY_POINT":
            self.earned_vp += 1

    def roll(self, number):
        own, other, site = (table[number] for table in self.p.yields[self.robber_moved])
        for i, (mine, rival, at_site) in enumerate(zip(own, other, site, strict=True)):
            if not self.site and self.bank[i] >= mine + rival + at_site:
                self.lost[i] += at_site
            payout = mine + at_site * self.site
            if payout + rival <= self.bank[i]:
                self.hand[i] += payout
                self.rivals[i] += rival
                self.bank[i] -= payout + rival

    def next_card(self, turn):
        if (
            self.held["KNIGHT"]
            and self.knights + self.held["KNIGHT"] >= self.p.army
            and not self.army_award
        ):
            order = ("KNIGHT", "YEAR_OF_PLENTY", "MONOPOLY", "ROAD_BUILDING")
        else:
            order = ("YEAR_OF_PLENTY", "MONOPOLY", "ROAD_BUILDING", "KNIGHT")
        return next(
            (
                k
                for k in order
                if self.held[k]
                and (turn or k in self.p.playable)
                and (k != "ROAD_BUILDING" or self.p.can_play_roads)
                and (k != "YEAR_OF_PLENTY" or any(self.bank))
            ),
            None,
        )

    def use_knight(self):
        self.played = True
        self.held["KNIGHT"] -= 1
        self.robber_moved = True
        self.knights += 1
        if self.knights >= self.p.army and not self.army_award:
            self.earned_vp += 2
            self.army_award = True

    def before_own_roll(self, turn):
        self.played = False
        if self.bought is not None and self.bought + 1 == turn:
            self.held[self.card] += 1
        if self.next_card(turn) == "KNIGHT":
            self.use_knight()

    def play(self, turn, goal, rates):
        if self.played:
            return
        card = self.next_card(turn)
        if card is None:
            return
        if card == "KNIGHT":
            self.use_knight()
            return
        self.played = True
        self.held[card] -= 1
        if card == "ROAD_BUILDING":
            self.roads_played = True
            if self.p.road_award and not self.road_award:
                self.earned_vp += 2
                self.road_award = True
        elif card == "MONOPOLY":
            # Choose the best publicly expected haul for the intended recipe.
            def price(i):
                after = [
                    n + (self.rivals[i] if j == i else 0) - goal[j] for j, n in enumerate(self.hand)
                ]
                open_cost = sum(max(0, -x) for x in after) - sum(
                    max(0, x) // r for x, r in zip(after, rates, strict=True)
                )
                return max(0, open_cost), -self.rivals[i], i

            i = min(range(5), key=price)
            self.hand[i] += self.rivals[i]
            self.rivals[i] = 0
        else:
            for _ in range(2):
                candidates = [i for i, stock in enumerate(self.bank) if stock]
                if not candidates:
                    break
                i = max(candidates, key=lambda j: (goal[j] - self.hand[j], -rates[j], j))
                self.bank[i] -= 1
                self.hand[i] += 1

    def spend(self, turn, deadline, use_port):
        p = self.p
        rates = p.new_rates if self.site and use_port else p.old_rates
        city = p.city and (self.site or p.existing_city_site)
        goal = (
            _SITE
            if not self.site
            else (_CARD if self.card and self.bought is None else (_CITY if city else _SITE))
        )
        self.play(turn, goal, rates)
        if not self.site and 4 * turn < deadline and _pay(self.hand, self.bank, _SITE, rates):
            self.site = True
            self.earned_vp += 1
            if p.cut and not self.road_award:
                self.road_award = True
                self.earned_vp += 2
            if use_port:
                rates = p.new_rates
        if self.card and self.bought is None and _pay(self.hand, self.bank, _CARD, rates):
            self.bought = turn
            self.earned_vp += int(self.card == "VICTORY_POINT")
        # Reserve the paired purchase first. At the final checkpoint an alternative point still counts.
        if not self.extra and (
            turn == 2 or (self.site and (self.card is None or self.bought is not None))
        ):
            second_site = p.second or (self.roads_played and p.road_site)
            extra_city = p.city and (self.site or p.existing_city_site)
            if (extra_city and _pay(self.hand, self.bank, _CITY, rates)) or (
                second_site
                and p.own.settlements_left > int(self.site)
                and _pay(self.hand, self.bank, _SITE, rates)
            ):
                self.earned_vp += 1
                self.extra = True


def _line(position, card, card_first, use_port=True):
    total = 0
    lost = np.zeros(5)
    recovered = 0
    cap = position.view.rules.victory_points - position.view.own_victory_points
    for path, deadline in zip(_DICE, position.deadlines, strict=True):
        branch = _Path(position, card, card_first)
        for turn in range(3):
            if turn:
                for number in path[4 * turn - 4 : 4 * turn - 1]:
                    branch.roll(number)
                branch.before_own_roll(turn)
                branch.roll(path[4 * turn - 1])
            branch.spend(turn, deadline, use_port)
            total += min(cap, branch.earned_vp)
        lost += branch.lost
        recovered += branch.site
    return total / (3 * len(_DICE)), lost / len(_DICE), recovered / len(_DICE)


def price_waiting_cost(view: Observation, target: int) -> WaitingCostPrice | None:
    """Price two legal purchase orders on a standard four-seat post-roll menu.

    Score additional VP held, averaged at the ends of this and the next two own turns.
    Each line can add one further city or compatible settlement; its new production
    is outside the forecast. For settlement first
    compare retaining resources against purchasing the same blind card when funded.
    The plan is chosen by its expectation over card types. Rival hands and consumption
    beyond the one-road site race, robber sevens, trades between players, and steals
    are not simulated. Only public and own-seat information enters the calculation.
    """
    if (
        not _context_supported(view)
        or view.rules != RulesConfig.standard()
        or len(view.players) != 4
        or {p.player_id for p in view.players} != set(range(4))
        or view.player_id not in range(4)
        or len(view.hand) != len(RESOURCES)
        or len(view.development) != len(_CARDS)
        or min(view.development) < 0
        or not 0 <= view.robber_tile < len(view.board.tiles)
        or not isinstance(target, int)
        or not 0 <= target < len(view.board.vertices)
        or not any(a.kind == "BUILD_SETTLEMENT" and a.target == target for a in view.legal_actions)
        or not any(a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions)
        or any(n < max(a, b) for n, a, b in zip(view.hand, _SITE, _CARD, strict=True))
    ):
        return None
    probabilities = _unseen(view)
    if probabilities is None:
        return None
    position = _Position(view, target)
    if min(position.rival_stock) < 0:
        return None

    def settle_first(use_port):
        hold, _, _ = _line(position, None, False, use_port)
        buy_later = sum(
            weight * _line(position, face, False, use_port)[0]
            for face, weight in probabilities.items()
            if weight
        )
        return max(hold, buy_later)

    port_available = position.new_rates != position.old_rates
    basic = settle_first(False)
    # A port holder can keep the same spending strategy and set aside any saved cards.
    settle = max(basic, settle_first(True)) if port_available else basic
    port_value = settle - basic
    faces = {}
    lost = np.zeros(5)
    recovered = 0.0
    for face, weight in probabilities.items():
        if weight:
            value, income, acquired = _line(position, face, True)
            if port_available:
                old_value, old_income, old_acquired = _line(position, face, True, False)
                if old_value > value:
                    value, income, acquired = old_value, old_income, old_acquired
            faces[face] = value
            lost += weight * income
            recovered += weight * acquired
    card = sum(probabilities[face] * value for face, value in faces.items())
    margin = card - settle
    return WaitingCostPrice(
        target,
        margin > _CLOSE,
        margin,
        settle,
        card,
        tuple(map(float, lost)),
        port_value,
        recovered,
        probabilities,
        faces,
    )
