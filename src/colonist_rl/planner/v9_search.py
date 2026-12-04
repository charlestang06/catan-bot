"""Compare legal purchases using shared stochastic production and development-card continuations."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Building, Observation, Road
from ..settlement_sites import connected_settlement_sites
from .destination_roads import _routes
from .immediate_turn_win import immediate_win_action
from .policy import V9PlannerBase
from .public_turn_planner import _context_supported
from .road_plan_value import board_production, maritime_ratios
from .v9_planning import _award_edges

SITE, CITY, ROAD, CARD = "BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"
BANK, WAIT = "MARITIME_TRADE", "END_TURN"
KINDS = {SITE, CITY, ROAD, CARD, BANK, WAIT}
_STANDARD = RulesConfig.standard()
_N, _T = 12, 5
_SITE, _CITY, _ROAD, _CARD = (np.array(PUBLIC_BUILD_COSTS[k]) for k in (SITE, CITY, ROAD, CARD))
_RNG = np.random.default_rng(506218)
_DICE = _RNG.integers(1, 7, (2, _N, _T, 4)).sum(axis=0)
_HAZARD = _RNG.uniform(size=(_N, _T))
# Deterministic random permutations of the unknown-card multiset, shared by all actions.
_SHUFFLES = _RNG.random((_N, 25))
_STEAL = _RNG.choice(5, (_N, _T))
_STRATA = _RNG.permutation(_N)
_TERMS = np.array([1.05, 1.05, 1.0, 1.20, 1.14])
_CAP = 4


@lru_cache(maxsize=96)
def _income(board, robber_tile):
    info = board_production(board)
    income = info.by_site_and_roll[:, _DICE].sum(axis=3)
    tile = board.tiles[robber_tile]
    if tile.number:
        exposed = np.cumsum((_DICE == 7).reshape(_N, -1), 1).reshape(_DICE.shape) == 0
        loss = ((_DICE == tile.number) & exposed).sum(axis=2)
        income[list(board.tile_vertices[robber_tile]), :, :, RESOURCES.index(tile.resource)] -= loss
    return income


@dataclass
class Geometry:
    homes: list
    cities: list
    sites: list
    distances: list
    ratios: np.ndarray


def _geometry(view, actor, threatened):
    info = board_production(view.board)
    homes = [b for b in view.buildings if b.owner == actor.player_id]
    rates = sum((info.pips[b.vertex] * b.level for b in homes), np.zeros(5))
    quality = info.pips @ (_TERMS + 2 / (4 + rates))
    ratios = maritime_ratios(info.ports, (b.vertex for b in homes))
    routes = _routes(view, min(2, actor.roads_left))
    candidates = []
    for site, paths in routes.items():
        port_gain = 0
        if site in info.ports:
            new = maritime_ratios(info.ports, [site])
            port_gain = rates @ (1 / np.minimum(ratios, new) - 1 / ratios)
        candidates.append((site, paths, quality[site] + 1.7 * port_gain))
    # A single sequential expansion portfolio. Roads already built along its
    # earlier path can be reused and adjacent target sites exclude each other.
    sites, distances, taken, excluded = [], [], set(), set()
    while candidates and len(sites) < _CAP:
        choices = []
        for site, paths, score in candidates:
            if site in excluded:
                continue
            path = min(paths, key=lambda p: (sum(e not in taken for e in p), len(p), p))
            steps = sum(e not in taken for e in path)
            choices.append(
                (
                    score - 5 * steps - (1.5 if site in threatened and steps else 0),
                    -steps,
                    -site,
                    path,
                )
            )
        if not choices:
            break
        _, distance, vertex, path = max(choices)
        site = -vertex
        sites.append(site)
        distances.append(-distance)
        taken.update(path)
        excluded.update((site, *info.edges_by_neighbor[site]))
    cities = sorted((b.vertex for b in homes if b.level == 1), key=lambda v: -quality[v])
    return Geometry(homes, cities, sites, distances, ratios)


def _cards(view, rivals, *, shuffles=_SHUFFLES, strata=_STRATA):
    worlds = len(strata)
    counts = np.array(view.rules.development_cards) - np.array(view.development)
    counts[0] -= sum(p.played_knights for p in view.players)
    for index, kind in enumerate(("PLAY_YEAR_OF_PLENTY", "PLAY_MONOPOLY", "PLAY_ROAD_BUILDING"), 1):
        counts[index] -= len({e.sequence for e in view.events if e.kind.startswith(kind)})
    cards = np.repeat(np.arange(5), np.maximum(0, counts))
    if not len(cards):
        return (
            np.empty((worlds, 0), int),
            np.zeros((worlds, len(rivals)), int),
            np.zeros((worlds, len(rivals)), int),
        )
    order = np.argsort(shuffles[:, : len(cards)], axis=1)
    # Reserve one representative of each quantile for the blind first card.
    # Remaining assignments are exchangeable conditional on that face.
    first = np.minimum(len(cards) - 1, ((strata + 0.5) * len(cards) / worlds).astype(int))
    for j, which in enumerate(first):
        pos = int(np.flatnonzero(order[j] == which)[0])
        order[j, [0, pos]] = order[j, [pos, 0]]
    faces = cards[order]
    held = sum(p.development_count for p in rivals)
    remaining = max(0, len(cards) - held)
    knights, vp, start = [], [], remaining
    for p in rivals:
        hand = faces[:, start : start + p.development_count]
        knights.append((hand == 0).sum(1))
        vp.append((hand == 4).sum(1))
        start += p.development_count
    if view.development_cards_remaining is not None:
        remaining = min(remaining, max(0, view.development_cards_remaining))
    return faces[:, :remaining], np.array(knights).T, np.array(vp).T


@dataclass
class Position:
    action: Action
    geometry: Geometry
    hand: np.ndarray
    points: int
    award_distance: int
    road_stock: int
    site_stock: int
    city_stock: int


def _positions(view, choices, own, rivals):
    threatened = set()
    for rival in rivals:
        for site in connected_settlement_sites(
            view.board, view.buildings, view.roads, rival.player_id
        ):
            threatened.update((site, *board_production(view.board).edges_by_neighbor[site]))
    base = _geometry(view, own, threatened)
    need = max(5, max(r.longest_road for r in rivals) + 1)
    wins = (
        {}
        if own.has_longest_road
        else _award_edges(
            view.board, view.buildings, view.roads, view.player_id, need, own.roads_left
        )
    )
    any_road = min(wins.values(), default=99)
    result = []
    for action in choices:
        kind, site = action.kind, action.target
        geom, distance, stock, settlements, cities = (
            base,
            any_road,
            own.roads_left,
            own.settlements_left,
            own.cities_left,
        )
        score = view.own_victory_points
        hand = np.array(view.hand)
        if kind in PUBLIC_BUILD_COSTS:
            hand -= PUBLIC_BUILD_COSTS[kind]
        if kind == BANK:
            hand += np.array(action.receive) - action.give
        if kind == CITY:
            buildings = tuple(
                replace(b, level=2) if b.vertex == site else b for b in view.buildings
            )
            geom = _geometry(replace(view, buildings=buildings), own, threatened)
            score += 1
            settlements += 1
            cities -= 1
        elif kind == SITE:
            buildings = (*view.buildings, Building(site, own.player_id, 1))
            geom = _geometry(replace(view, buildings=buildings), own, threatened)
            settlements -= 1
            score += 1
        elif kind == ROAD:
            stock -= 1
            distance = wins[site] - 1 if site in wins else any_road
            if distance == 0:
                score += 2
            roads = (*view.roads, Road(site, own.player_id))
            geom = _geometry(replace(view, roads=roads), replace(own, roads_left=stock), threatened)
        result.append(Position(action, geom, hand, score, distance, stock, settlements, cities))
    return result, threatened


def _pay(hand, cost, ratios):
    """Preserve recipe ingredients and debit every exchange from the surplus."""
    balance = hand - cost
    missing = np.maximum(-balance, 0).sum(1)
    paid = np.maximum(balance, 0)
    row = np.arange(len(hand))
    for i in range(int(missing.max(initial=0))):
        donor = np.argmax(
            np.where(paid >= ratios, 50 - ratios * 5 + np.minimum(paid, 15) * 0.2, -100), axis=1
        )
        use = missing > i
        paid[row[use], donor[use]] -= ratios[row[use], donor[use]]
    return paid


def search_values(view: Observation, *, scenarios=None):
    """Return the modeled score for each legal economic root afterstate."""
    if view.rules != _STANDARD or not _context_supported(view):
        return {}
    choices = [a for a in view.legal_actions if a.kind in KINDS]
    if len(choices) < 2:
        return {}
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    states, threatened = _positions(view, choices, own, rivals)
    if scenarios is None:
        worlds = _N
        hazard, steal = _HAZARD, _STEAL
        weekly = _income(view.board, view.robber_tile)
        faces, rival_knights, rival_vp = _cards(view, rivals)
    else:
        worlds = len(scenarios.dice)
        hazard, steal = scenarios.hazard, scenarios.steal
        weekly = scenarios.income(view.board, view.robber_tile)
        faces, rival_knights, rival_vp = _cards(
            view, rivals, shuffles=scenarios.shuffles, strata=scenarios.strata
        )
    if np.all(np.array(view.hand) >= _CARD) and not any(a.kind == CARD for a in choices):
        faces = faces[:, :0]
    # Two continuations share each world: expansion-oriented and card-oriented.
    m = len(states)
    state = np.repeat(np.arange(m), 2 * worlds)
    world = np.tile(np.arange(worlds), 2 * m)
    card_style = np.tile(np.repeat((0, 1), worlds), m)
    rows = np.arange(len(state))
    info = board_production(view.board)
    empty = len(info.pips)
    site_weekly = np.concatenate((weekly, np.zeros_like(weekly[:1])))
    home_pips = np.r_[info.pips.sum(1), 0]
    contested = np.array([i in threatened for i in range(empty + 1)])
    ratio_by_site = np.array([maritime_ratios(info.ports, [i]) for i in range(empty + 1)])

    def slots(seq, fill):
        return (list(seq) + [fill] * 12)[:12]

    g = [p.geometry for p in states]
    sites = np.array([slots(q.sites, empty) for q in g])[state]
    distances = np.array([slots(q.distances, 99) for q in g])[state]
    upgrade = np.array([slots(q.cities, empty) for q in g])[state]
    city_tail = np.array([len(q.cities) for q in g])[state]
    site_index = np.zeros(len(rows), int)
    city_index = site_index.copy()
    hand = np.array([p.hand for p in states])[state]
    ratios = np.array([q.ratios for q in g])[state]
    gains = np.array(
        [sum((weekly[b.vertex] * b.level for b in q.homes), np.zeros_like(weekly[0])) for q in g]
    )[state, world]
    goal = view.rules.victory_points
    points = np.array([p.points for p in states])[state]
    road_stock = np.array([p.road_stock for p in states])[state]
    site_stock = np.array([p.site_stock for p in states])[state]
    city_stock = np.array([p.city_stock for p in states])[state]
    road_distance = np.array([p.award_distance for p in states])[state]
    drawn = np.zeros(len(rows), int)
    knights = np.full(len(rows), view.development[0], int)
    played = np.full(len(rows), own.played_knights, int)
    army = np.full(len(rows), own.has_largest_army)
    free = np.zeros(len(rows), int)
    road_cards = np.full(len(rows), view.development[3], int)
    resource_cards = np.full(len(rows), sum(view.development[1:3]), int)
    card_root = np.array([p.action.kind == CARD for p in states])[state]
    wait_root = np.array([p.action.kind == WAIT for p in states])[state]

    # Only the current face of a bought card is observed by subsequent decisions.
    def draw(mask):
        selected = rows[mask & (drawn < faces.shape[1])]
        if len(selected):
            face = faces[world[selected], drawn[selected]]
            drawn[selected] += 1
            points[selected] += face == 4
            knights[selected] += face == 0
            road_cards[selected] += face == 3
            resource_cards[selected] += (face == 1) | (face == 2)

    draw(card_root)
    # A rival clock conditions the time available for building income or waiting on a Knight.
    rival_clock = np.min(
        np.maximum(1, (goal - np.array([p.victory_points for p in rivals]) - rival_vp) * 2.1),
        axis=1,
    )[world]
    won = np.zeros(len(rows), bool)
    value = np.zeros(len(rows))
    # The search gets six purchase opportunities: the rest of this turn and five own turns.
    for turn in range(_T + 1):
        rival_played = np.max(
            np.array([p.played_knights for p in rivals]) + np.minimum(turn, rival_knights), axis=1
        )[world]
        if turn:
            if scenarios is not None:
                scenarios.apply_rolls(
                    hand, gains, world, turn - 1, view.rules.robber_discard_threshold
                )
            else:
                # A seven with an exposed hand approximates the normal half-hand discard.
                seven = np.any(_DICE[:, turn - 1] == 7, axis=1)[world]
                losses = seven & (hand.sum(1) > view.rules.robber_discard_threshold)
                if losses.any():
                    exposed = hand[losses]
                    discard = exposed // 2
                    stray = exposed.sum(1) // 2 - discard.sum(1)
                    for i in range(int(stray.max(initial=0))):
                        extra = stray > i
                        donor = np.argmax(exposed - 2 * discard, axis=1)
                        discard[np.flatnonzero(extra), donor[extra]] += 1
                    hand[losses] -= discard
                hand += gains[:, turn - 1]
            use_knight = knights > 0
            played += use_knight
            knights -= use_knight
            hand[rows[use_knight], steal[world[use_knight], turn - 1]] += 1
            take = ~army & (played >= 3) & (played > rival_played)
            lose = army & (rival_played >= 3) & (rival_played > played)
            points += 2 * take - 2 * lose
            army = (army | take) & ~lose
            play_roads = ~use_knight & (road_cards > 0)
            free += 2 * play_roads
            road_cards -= play_roads
            play_resources = ~use_knight & ~play_roads & (resource_cards > 0)
            if play_resources.any():
                for _ in range(2):
                    resource = np.argmax(_CITY + _CARD - hand, axis=1)
                    hand[rows[play_resources], resource[play_resources]] += 1
                resource_cards -= play_resources
            # A currently reachable enemy site can close before our next build.
            at_site = sites[rows, site_index]
            gone = contested[at_site] & (hazard[world, turn - 1] < 0.25)
            site_index += gone

        at_site = sites[rows, site_index]
        at_city = upgrade[rows, city_index]
        d = distances[rows, site_index]
        site_road = np.maximum(0, d - free)
        award_road = np.maximum(0, road_distance - free)
        costs = np.stack(
            (
                np.broadcast_to(_CITY, hand.shape),
                _SITE + site_road[:, None] * _ROAD,
                np.broadcast_to(_CARD, hand.shape),
                award_road[:, None] * _ROAD,
            ),
            axis=1,
        )
        balance = hand[:, None, :] - costs
        deficits = np.maximum(-balance, 0).sum(2)
        credits = (np.maximum(balance, 0) // ratios[:, None, :]).sum(2)
        allowed = (deficits <= credits) & np.stack(
            (
                (city_stock > 0) & (at_city != empty),
                (site_stock > 0) & (at_site != empty) & (d <= road_stock),
                drawn < faces.shape[1],
                (road_distance > 0) & (road_distance <= road_stock),
            ),
            axis=1,
        )
        need = np.maximum(1, np.maximum(3, rival_played + 1) - played - knights)
        preferences = (
            np.stack(
                (
                    1.10 + 0.065 * home_pips[at_city] + 0.12 * (site_stock == 0),
                    1.06
                    + 0.055 * home_pips[at_site]
                    - 0.15 * site_road
                    + 0.23 * contested[at_site],
                    0.67
                    + 0.42 * card_style
                    + (~army & (played + knights < np.maximum(3, rival_played + 1))) * (1.05 / need)
                    + 0.20 * (points >= goal - 2),
                    2.24 - 0.19 * award_road,
                ),
                axis=1,
            )
            - 0.09 * deficits
        )
        best = np.argmax(np.where(allowed, preferences, -999), axis=1)
        active = allowed.any(1) & ~won & (points < goal)
        if not turn:
            active &= ~wait_root
        buy_city, buy_site, buy_card, buy_award = (active & (best == i) for i in range(4))
        # Cheaper future credits never bypass the real first legal exchange. Actual
        # play chooses one original menu action and recomputes on the next menu.
        if active.any():
            hand[active] = _pay(hand[active], costs[rows[active], best[active]], ratios[active])
        points += buy_city | buy_site
        points += buy_award * 2
        road_stock -= np.where(buy_site, d, 0) + np.where(buy_award, road_distance, 0)
        free -= np.where(buy_site, np.minimum(free, d), 0) + np.where(
            buy_award, np.minimum(free, road_distance), 0
        )
        road_distance[buy_award] = 0
        if buy_site.any():
            indices = rows[buy_site]
            upgrade[indices, city_tail[indices]] = at_site[indices]
            city_tail[indices] += 1
            ratios[indices] = np.minimum(ratios[indices], ratio_by_site[at_site[indices]])
        if buy_city.any() or buy_site.any():
            vertex = np.where(buy_city, at_city, np.where(buy_site, at_site, empty))
            gains += site_weekly[vertex, world]
        site_stock += buy_city.astype(int) - buy_site
        city_stock -= buy_city
        site_index += buy_site
        city_index += buy_city
        draw(buy_card)
        finish = (points >= goal) & ~won
        # A finish before the strongest rival clock gets full race credit.
        value += finish * (1.4 + 1.6 * (turn <= rival_clock)) * (0.91**turn)
        won |= finish
        value += np.where(won, goal, np.minimum(points, goal)) * (0.92**turn) / (_T + 1)
    value += (~won) * (0.14 * np.minimum(2, knights) + 0.035 * np.minimum(8, hand.sum(1)))
    value += 0.26 * np.where(won, goal, np.minimum(points, goal))
    score = value.reshape(m, 2, worlds).mean(axis=2).max(axis=1)
    return {action: float(v) for action, v in zip(choices, score, strict=True)}


class SearchPolicy(V9PlannerBase):
    """Rank legal economic decisions after v8's exact tactical win searches."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.plan_counts = Counter()
        self.search_last = None

    def act(self, view):
        ordinary = super().act(view)
        if (
            ordinary.kind not in KINDS
            or not _context_supported(view)
            or len(view.legal_actions) < 2
        ):
            return ordinary
        if self._finisher.certified_action is ordinary or immediate_win_action(view) is not None:
            return ordinary
        values = search_values(view)
        if ordinary not in values:
            return ordinary
        best = max(values, key=lambda action: (values[action], action == ordinary))
        margin = 0.16 + 0.12 * (ordinary.kind in (SITE, CITY) and best.kind in (WAIT, BANK))
        if values[best] - values[ordinary] < margin:
            best = ordinary
        self.search_last = (ordinary, best, values)
        self.plan_counts["quoted"] += 1
        if best != ordinary:
            self.plan_counts["changed"] += 1
            self.plan_counts[f"{ordinary.kind}->{best.kind}"] += 1
        return best
