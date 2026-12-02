"""Public, action-conditioned targets for the next own post-roll decision."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import pairwise
from math import prod

from .contracts import RESOURCES, ZERO, Action, Building, Observation, Road
from .settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)

NONE, DIRECT, BANK = range(3)
_POINT_BUILDS = {"BUILD_SETTLEMENT": (1, 1, 1, 1, 0), "BUILD_CITY": (0, 0, 0, 2, 3)}
_COSTS = {
    **_POINT_BUILDS,
    "BUILD_ROAD": (1, 1, 0, 0, 0),
    "BUY_DEVELOPMENT_CARD": (0, 0, 1, 1, 1),
}


@dataclass(frozen=True)
class ForecastTargets:
    point_opportunity: int | None
    site_open: bool | None
    rival_point: bool | None
    rival_win: bool | None


@dataclass(frozen=True)
class ForecastRow:
    view: Observation
    action_index: int
    site: int | None
    targets: ForecastTargets | None = None

    def __post_init__(self):
        if self.view.bank is not None or self.view.beliefs:
            raise ValueError(
                "forecast inputs must omit simulator-sampled beliefs and bank inventory"
            )
        if self.view.player_id != self.view.context.actor:
            raise ValueError("forecast rows require a focal player decision")
        if type(self.action_index) is not int or not 0 <= self.action_index < len(
            self.view.legal_actions
        ):
            raise ValueError("executed action index is outside the original legal menu")
        if self.site is not None and (
            type(self.site) is not int or not 0 <= self.site < len(self.view.board.vertices)
        ):
            raise ValueError("contested site is outside the board")

    @property
    def action(self) -> Action:
        return self.view.legal_actions[self.action_index]


@dataclass(frozen=True)
class ForecastProbabilities:
    opportunity: tuple[float, float, float]
    site_open: float | None
    rival_point: float
    rival_win: float


def public_forecast_view(view: Observation) -> Observation:
    """Preserve the legal menu and permitted hand, pieces, events and card counts."""
    if view.bank is None and not view.beliefs:
        return view
    return replace(view, beliefs=(), bank=None)


def post_roll_decision(view: Observation) -> bool:
    context = view.context
    return (
        context.kind == "PLAY_TURN"
        and context.actor == context.turn_owner == view.player_id
        and context.has_rolled
        and context.free_roads == 0
        and any(a.kind == "END_TURN" for a in view.legal_actions)
    )


def _geometry_recipes(view: Observation, player_id: int) -> tuple[tuple[int, ...], ...]:
    player = next(p for p in view.players if p.player_id == player_id)
    recipes = []
    if player.settlements_left and connected_settlement_sites(
        view.board, view.buildings, view.roads, player_id
    ):
        recipes.append(_POINT_BUILDS["BUILD_SETTLEMENT"])
    if player.cities_left and any(b.owner == player_id and b.level == 1 for b in view.buildings):
        recipes.append(_POINT_BUILDS["BUILD_CITY"])
    return tuple(recipes)


def _covers(hand, cost) -> bool:
    return all(have >= need for have, need in zip(hand, cost, strict=True))


def point_opportunity(view: Observation) -> int:
    """Exact direct build, or a point build funded by one exact menu bank trade."""
    if any(a.kind in _POINT_BUILDS for a in view.legal_actions):
        return DIRECT
    recipes = _geometry_recipes(view, view.player_id)
    if not recipes:
        return NONE
    for action in view.legal_actions:
        if action.kind == "MARITIME_TRADE":
            after = _exchange(view.hand, action)
            if min(after) >= 0 and any(_covers(after, cost) for cost in recipes):
                return BANK
    return NONE


def _exchange(hand, action: Action) -> tuple[int, ...]:
    return tuple(h - g + r for h, g, r in zip(hand, action.give, action.receive, strict=True))


def _site_distances(view: Observation, player_id: int, excluded) -> dict[int, int]:
    actor = next(p for p in view.players if p.player_id == player_id)
    if not actor.settlements_left:
        return {}
    direct = connected_settlement_sites(view.board, view.buildings, view.roads, player_id)
    distances = {}
    if actor.roads_left:
        edges = connectable_road_edges(view.board, view.buildings, view.roads, player_id)
        distances.update((v, 1) for e in edges for v in view.board.edges[e] if v not in excluded)
    distances.update((v, 0) for v in direct)
    return distances


def nominate_contested_site(view: Observation) -> int | None:
    """Choose a currently vacant site that own and rival roads can reach within one edge."""
    if not post_roll_decision(view):
        return None
    excluded = settlement_exclusion(view.board, view.buildings)
    own = _site_distances(view, view.player_id, excluded)
    if not own:
        return None
    rival = {}
    for player in view.players:
        if player.player_id != view.player_id:
            for site, distance in _site_distances(view, player.player_id, excluded).items():
                rival[site] = min(distance, rival.get(site, distance))
    common = own.keys() & rival.keys()
    if not common:
        return None
    pips = {
        site: sum(
            6 - abs(7 - tile.number)
            for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True)
            if tile.number and site in vertices
        )
        for site in common
    }
    return min(common, key=lambda site: (own[site], rival[site], -pips[site], site))


def forecast_targets(
    rows: tuple[ForecastRow, ...],
    score_trace: tuple[tuple[int, tuple[int, ...]], ...],
    *,
    terminated: bool,
    winner: int | None,
) -> tuple[ForecastTargets | None, ...]:
    """Join future public observations by version and censor unobserved targets."""
    if not rows:
        return ()
    focal = rows[0].view.player_id
    if any(row.view.player_id != focal for row in rows) or any(
        a.view.context.version >= b.view.context.version for a, b in pairwise(rows)
    ):
        raise ValueError("forecast rows must be a chronological single-player history")
    if bool(winner is not None) != terminated:
        raise ValueError("terminal winner must agree with episode status")
    groups = {}
    for row in rows:
        if post_roll_decision(row.view):
            groups.setdefault(row.view.context.turn_number, row.view)
    turns = list(groups)
    next_roll = dict(zip(turns, (groups[t] for t in turns[1:])))
    labels = []
    for row in rows:
        view = row.view
        if not post_roll_decision(view):
            labels.append(None)
            continue
        future = next_roll.get(view.context.turn_number)
        stop_version = future.context.version if future is not None else float("inf")
        before = {p.player_id: p.victory_points for p in view.players if p.player_id != focal}
        point = any(
            scores[seat] > initial
            for version, scores in score_trace
            if view.context.version < version <= stop_version
            for seat, initial in before.items()
        )
        observed_end = future is not None or terminated
        site_open = None
        if row.site is not None and future is not None:
            # Claiming the site yourself secures the opportunity.
            site_open = any(
                b.vertex == row.site and b.owner == focal for b in future.buildings
            ) or row.site not in settlement_exclusion(future.board, future.buildings)
        labels.append(
            ForecastTargets(
                point_opportunity(future) if future is not None else None,
                site_open,
                point if observed_end or point else None,
                (future is None and winner != focal) if observed_end else None,
            )
        )
    return tuple(labels)


@lru_cache(maxsize=2048)
def _dice_distribution(per_roll, count: int):
    single = Counter()
    for roll, resource in enumerate(per_roll, 2):
        single[resource] += 6 - abs(roll - 7)
    totals = Counter({ZERO: 1})
    for _ in range(count):
        following = Counter()
        for current, weight in totals.items():
            for delta, pip in single.items():
                total = tuple(a + b for a, b in zip(current, delta, strict=True))
                following[total] += weight * pip
        totals = following
    return tuple(totals.items())


def _per_roll(view: Observation, player_id: int):
    buildings = {b.vertex: b.level for b in view.buildings if b.owner == player_id}
    counts = [[0] * 5 for _ in range(11)]
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if tile.number and tile.id != view.robber_tile:
            counts[tile.number - 2][RESOURCES.index(tile.resource)] += sum(
                buildings.get(vertex, 0) for vertex in vertices
            )
    return tuple(map(tuple, counts))


def _project_root(view: Observation, action: Action) -> Observation:
    hand, buildings, roads = view.hand, view.buildings, view.roads
    players = view.players
    if action.kind == "MARITIME_TRADE":
        hand = _exchange(hand, action)
    elif action.kind == "PLAY_YEAR_OF_PLENTY":
        hand = tuple(
            h + (r == action.resource) + (r == action.second_resource)
            for h, r in zip(hand, RESOURCES, strict=True)
        )
    elif action.kind in _COSTS:
        hand = tuple(h - cost for h, cost in zip(hand, _COSTS[action.kind], strict=True))
        if action.kind == "BUILD_ROAD":
            roads = (*roads, Road(action.target, view.player_id))
        elif action.kind in _POINT_BUILDS:
            cities = action.kind == "BUILD_CITY"
            buildings = tuple(b for b in buildings if b.vertex != action.target) + (
                Building(action.target, view.player_id, 2 if cities else 1),
            )
            players = tuple(
                replace(
                    p,
                    cities_left=p.cities_left - int(cities),
                    settlements_left=p.settlements_left + (1 if cities else -1),
                )
                if p.player_id == view.player_id
                else p
                for p in players
            )
    return replace(view, hand=hand, buildings=buildings, roads=roads, players=players)


def _ratios(view: Observation) -> tuple[int, ...]:
    own = {b.vertex for b in view.buildings if b.owner == view.player_id}
    return tuple(
        min(
            (
                4,
                *(
                    port.ratio
                    for port in view.board.ports
                    if own.intersection(port.vertices) and port.resource in (resource, None)
                ),
            )
        )
        for resource in RESOURCES
    )


def _fundable_one_trade(hand, cost, ratios) -> bool:
    return sum(max(0, n - h) for h, n in zip(hand, cost, strict=True)) == 1 and any(
        h - n >= rate for h, n, rate in zip(hand, cost, ratios, strict=True)
    )


def analytic_forecast(row: ForecastRow) -> ForecastProbabilities:
    """Fixed four-roll production and public geometry control.

    The control applies the known root, follows a fixed board/robber through
    one round and assumes future bank stock permits an affordable exchange.
    Rival risks are bounded heuristics from geometry, count and nominal yield.
    """
    view = _project_root(row.view, row.action)
    recipes = _geometry_recipes(view, view.player_id)
    count = len(view.players)
    masses = [0, 0, 0]
    if recipes:
        ratios = _ratios(view)
        for delta, mass in _dice_distribution(_per_roll(view, view.player_id), count):
            hand = tuple(a + b for a, b in zip(view.hand, delta, strict=True))
            if any(_covers(hand, recipe) for recipe in recipes):
                masses[DIRECT] += mass
            elif any(_fundable_one_trade(hand, recipe, ratios) for recipe in recipes):
                masses[BANK] += mass
            else:
                masses[NONE] += mass
    else:
        masses[NONE] = 36**count
    excluded = settlement_exclusion(view.board, view.buildings)
    gains, wins, competing = [], [], []
    if row.site in excluded:
        secured = any(b.vertex == row.site and b.owner == view.player_id for b in view.buildings)
        site_open = float(secured)
    else:
        site_open = None
    for player in view.players:
        seat = player.player_id
        if seat == view.player_id:
            continue
        available = _geometry_recipes(view, seat)
        yield_rate = sum(
            (6 - abs(roll - 7)) * sum(cards) / 36
            for roll, cards in enumerate(_per_roll(view, seat), 2)
        )
        reach = _site_distances(view, seat, excluded) if row.site is not None else {}
        if row.site in reach:
            competing.append(
                min(0.75, (player.resource_count + count * yield_rate) / (18 + 8 * reach[row.site]))
            )
        # Development and awards can score even when neither build is reachable.
        likely_stock = player.resource_count + count * yield_rate
        gain = min(0.8, likely_stock / (18 if available else 45))
        gaps = view.rules.victory_points - player.victory_points
        hidden_credit = min(0.5, 0.1 * player.development_count)
        gains.append(gain)
        wins.append(gain if gaps <= 1 else gain * hidden_credit ** (gaps - 1))
    if row.site is not None and site_open is None:
        site_open = prod(1 - value for value in competing)
    return ForecastProbabilities(
        tuple(mass / 36**count for mass in masses),
        site_open,
        1 - prod(1 - value for value in gains),
        1 - prod(1 - value for value in wins),
    )
