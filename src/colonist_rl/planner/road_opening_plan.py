"""Choose a first setup road by forecasting a named expansion and its following city."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..board import RulesConfig
from ..contracts import Action, Observation
from ..settlement_sites import settlement_exclusion
from .opening_position_value import _pair_quality
from .road_plan_value import (
    HORIZON,
    ROAD_COST,
    ROLLS,
    SETTLEMENT_COST,
    BoardProduction,
    board_production,
    city_times,
    first_affordable,
    maritime_ratios,
    settlement_payment,
)

_STANDARD = RulesConfig.standard()
_DRAFT_ORDER = (0, 1, 2, 3, 3, 2, 1, 0)
_ROUTE_COST = ROAD_COST + SETTLEMENT_COST


@dataclass(frozen=True)
class OpeningRoadPlan:
    """Original legal action, live connecting edges, and optional first-road forecast scores."""

    action: Action
    target: int | None = None
    connector: int | None = None
    score: float | None = None
    incumbent_score: float | None = None
    alternate_target: int | None = None
    alternate_connector: int | None = None


@dataclass
class _DraftForecast:
    open_sites: set[int]
    homes: list[int]
    holdings: np.ndarray
    acquisition: np.ndarray
    paid: np.ndarray
    rival_dates: dict[int, np.ndarray]


def _finish_draft(view: Observation, board: BoardProduction, *, balanced: bool):
    sites = [[] for _ in range(view.rules.player_count)]
    available = set(range(len(board.pips)))

    def place(seat, site):
        sites[seat].append(site)
        available.difference_update((site, *board.edges_by_neighbor[site]))

    for building in view.buildings:
        place(building.owner, building.vertex)
    for seat in _DRAFT_ORDER[len(view.buildings) :]:
        held = board.pips[sites[seat]].sum(axis=0)
        pair = held + board.pips
        value = pair.sum(axis=1).astype(float)
        if balanced:
            # Same recipe weights as opening_position_value._pair_quality, across all sites.
            wood, brick, _sheep, wheat, ore = pair.T
            value += (
                np.minimum(wood, brick)
                + pair[:, :4].min(axis=1)
                + 1.7 * pair[:, 2:].min(axis=1)
                + 2 * np.minimum(wheat / 2, ore / 3)
                + 1.2 * np.count_nonzero(pair, axis=1)
            )
        chosen = max(available, key=lambda v: (value[v], -v))
        place(seat, chosen)
    return sites, available


def _forecast_draft(view: Observation, board: BoardProduction, *, balanced: bool) -> _DraftForecast:
    sites, available = _finish_draft(view, board, balanced=balanced)
    occupied_roads = {r.edge for r in view.roads}
    rival_dates = {}
    holdings = []
    rates = []
    for seat, pair in enumerate(sites):
        by_roll = board.by_site_and_roll[pair].sum(axis=0)
        cumulative = np.cumsum(by_roll[ROLLS], axis=1)
        opening_grant = board.by_site_and_roll[pair[1]].sum(axis=0)
        hand = view.hand if seat == view.player_id else 0
        holdings.append(cumulative[:, seat::4] + opening_grant + hand)
        rates.append(maritime_ratios(board.ports, pair))

    for road in view.roads:
        if road.owner == view.player_id:
            continue
        # A rival needs one more road and a settlement to claim the site or exclude it.
        when = first_affordable(holdings[road.owner], _ROUTE_COST, rates[road.owner])
        absolute_roll = 4 * when + road.owner
        blockers = {v for seat, pair in enumerate(sites) if seat != road.owner for v in pair}
        for tip in view.board.edges[road.edge]:
            if tip in blockers:
                continue
            for site, edge in board.edges_by_neighbor[tip].items():
                if site in available and edge not in occupied_roads:
                    for excluded in (site, *board.edges_by_neighbor[site]):
                        previous = rival_dates.get(excluded, 4 * HORIZON + 4)
                        rival_dates[excluded] = np.minimum(previous, absolute_roll)

    seat = view.player_id
    acquisition, paid = settlement_payment(holdings[seat], _ROUTE_COST, rates[seat])
    return _DraftForecast(available, sites[seat], holdings[seat], acquisition, paid, rival_dates)


def _target_score(view: Observation, board: BoardProduction, target: int, forecasts) -> float:
    seat = view.player_id
    income = np.cumsum(board.by_site_and_roll[target][ROLLS], axis=1)[:, seat::4]
    point_turns = 0
    for forecast in forecasts:
        if target not in forecast.open_sites:
            continue
        first = forecast.acquisition
        rates = maritime_ratios(board.ports, (*forecast.homes, target))
        city = city_times(forecast.holdings, income, first, forecast.paid, rates)
        # Evaluate both a contest and a rival choosing another action on the same dice.
        contested = forecast.rival_dates.get(target, 4 * HORIZON + 4) < 4 * first + seat
        credit = 2 * HORIZON - first - city
        point_turns += int(credit.sum() + credit[~contested].sum())
    return point_turns / (2 * len(forecasts) * len(ROLLS))


def choose_opening_road(view: Observation, ordinary: Action) -> OpeningRoadPlan:
    """Compare reachable harbors when the incumbent points exclusively inland."""
    unchanged = OpeningRoadPlan(ordinary)
    if (
        view.context.kind != "BUILD_INITIAL_ROAD"
        or ordinary.kind != "BUILD_ROAD"
        or view.rules != _STANDARD
        or len(view.board.tiles) != 19
        or len(view.board.vertices) != 54
        or len(view.legal_actions) < 2
        or not any(action is ordinary for action in view.legal_actions)
        or any(road.owner == view.player_id for road in view.roads)
    ):
        return unchanged
    # This forecast models the first wave of the four-seat snake, before any return picks.
    if sorted(b.owner for b in view.buildings) != list(range(view.player_id + 1)):
        return unchanged
    home = next(b.vertex for b in view.buildings if b.owner == view.player_id)
    board = board_production(view.board)
    if board.tiles_at_site[home] != 3:
        return unchanged

    occupied = {r.edge for r in view.roads}
    blocked = settlement_exclusion(view.board, view.buildings)
    targets_by_road = {}
    for action in view.legal_actions:
        if (
            action.kind != "BUILD_ROAD"
            or action.target is None
            or home not in view.board.edges[action.target]
        ):
            return unchanged
        a, b = view.board.edges[action.target]
        tip = b if a == home else a
        targets_by_road[action] = {
            target: edge
            for target, edge in board.edges_by_neighbor[tip].items()
            if edge != action.target and edge not in occupied and target not in blocked
        }
    current = targets_by_road[ordinary]
    if not current or any(v in board.ports or board.tiles_at_site[v] != 3 for v in current):
        return unchanged
    if not any(v in board.ports for targets in targets_by_road.values() for v in targets):
        return unchanged

    forecasts = [_forecast_draft(view, board, balanced=b) for b in (False, True)]
    edge_sites = {}
    edge_scores = {}
    for action, targets in targets_by_road.items():
        scores = {site: _target_score(view, board, site, forecasts) for site in targets}
        best_site = max(
            scores,
            key=lambda site: (scores[site], int(board.pips[site].sum()), -site),
            default=None,
        )
        edge_sites[action] = best_site
        edge_scores[action] = scores[best_site] if best_site is not None else 0.0
    best = max(edge_scores, key=lambda a: (edge_scores[a], a is ordinary, -a.target))
    target = edge_sites[best]
    if best is ordinary or target not in board.ports:
        return unchanged
    return OpeningRoadPlan(
        best, target, targets_by_road[best][target], edge_scores[best], edge_scores[ordinary]
    )


@dataclass(frozen=True)
class _Expansion:
    site: int
    connector: int
    junction: int


def _expansions(board, layout, home, edge, occupied, excluded) -> list[_Expansion]:
    """Exact open sites reachable with one more road from this setup road."""
    a, b = board.edges[edge]
    junction = b if a == home else a
    return [
        _Expansion(site, connector, junction)
        for site, connector in layout.edges_by_neighbor[junction].items()
        if connector != edge and connector not in occupied and site not in excluded
    ]


def _site_values(layout, homes, sites):
    own_pips = layout.pips[homes].sum(axis=0)
    before_quality = _pair_quality(own_pips)
    before_rates = maritime_ratios(layout.ports, homes)
    values = {}
    for site in sites:
        combined = own_pips + layout.pips[site]
        after_rates = maritime_ratios(layout.ports, (*homes, site))
        # Current production and the site's own production can benefit from this discount.
        maritime_gain = combined @ (1 / after_rates - 1 / before_rates)
        values[site] = float(_pair_quality(combined) - before_quality + maritime_gain)
    return values


def _destinations(routes, values, layout, prior_target):
    """Prefer independent alternatives when two roads lead to the same best site."""
    if not routes:
        return (), None, None
    ranked = sorted(
        routes, key=lambda r: (-values[r.site], r.site != prior_target, r.site, r.connector)
    )
    best_value = values[ranked[0].site]
    # Both directions can sometimes reach the same high-value destination. Choose the
    # approach that keeps the best backup if a rival closes the primary junction or site.
    best_key = ()
    primary = backup = None
    for route in ranked:
        if values[route.site] != best_value:
            break
        independent = next(
            (
                r
                for r in ranked
                if r.site != route.site
                and r.junction != route.junction
                and r.site not in layout.edges_by_neighbor[route.site]
            ),
            None,
        )
        other = independent or next((r for r in ranked if r.site != route.site), None)
        value = (
            best_value,
            values[independent.site] if independent else 0.0,
            values[other.site] if other else 0.0,
            len({r.site for r in routes}),
        )
        if value > best_key:
            primary, backup, best_key = route, other, value
    return best_key, primary, backup


def plan_setup_road(
    view: Observation, ordinary: Action, *, prior_target: int | None = None
) -> OpeningRoadPlan:
    """Name the first road's target and compare both available networks on the return pick.

    The first-road choice is always the frozen conditional choice. At the return pick the
    two real homes are known. Compare the best site in the two-road network, then its
    strongest independently reachable fallback. Equal road options keep the incumbent.
    """
    fallback = OpeningRoadPlan(ordinary)
    if (
        view.context.kind != "BUILD_INITIAL_ROAD"
        or view.rules != _STANDARD
        or len(view.board.tiles) != 19
        or len(view.board.vertices) != 54
        or not any(a is ordinary for a in view.legal_actions)
    ):
        return fallback
    # The observed prefix must actually contain the expected four-seat snake placements.
    placed = len(view.buildings)
    if not 1 <= placed <= len(_DRAFT_ORDER) or view.player_id != _DRAFT_ORDER[placed - 1]:
        return fallback
    if sorted(b.owner for b in view.buildings) != sorted(_DRAFT_ORDER[:placed]):
        return fallback
    if sorted(r.owner for r in view.roads) != sorted(_DRAFT_ORDER[: placed - 1]):
        return fallback
    board = view.board
    homes = [b.vertex for b in view.buildings if b.owner == view.player_id]
    own_roads = [r.edge for r in view.roads if r.owner == view.player_id]
    old_home = None
    if own_roads:
        old_homes = set(board.edges[own_roads[0]]).intersection(homes)
        if len(old_homes) != 1:
            return fallback
        old_home = old_homes.pop()
    home = next(v for v in homes if v != old_home)
    if any(
        a.kind != "BUILD_ROAD"
        or a.target is None
        or not 0 <= a.target < len(board.edges)
        or home not in board.edges[a.target]
        for a in view.legal_actions
    ):
        return fallback

    layout = board_production(board)
    excluded = settlement_exclusion(board, view.buildings)
    occupied = {r.edge for r in view.roads}
    existing = []
    if old_home is not None:
        existing = _expansions(board, layout, old_home, own_roads[0], occupied, excluded)
    first = not own_roads
    base = choose_opening_road(view, ordinary) if first else fallback
    choices = (base.action,) if first else view.legal_actions
    options = {}
    for action in choices:
        # The just-placed free edge cannot also be priced as a future paid connector.
        surviving = [r for r in existing if r.connector != action.target]
        options[action] = surviving + _expansions(
            board, layout, home, action.target, occupied, excluded
        )
    values = _site_values(layout, homes, {r.site for routes in options.values() for r in routes})
    if base.target is not None:
        # Keep the empirical first-road destination even if nominal production favors another.
        other = max(
            (r for r in options[base.action] if r.site != base.target),
            key=lambda r: (values[r.site], -r.site),
            default=None,
        )
        return (
            replace(base, alternate_target=other.site, alternate_connector=other.connector)
            if other
            else base
        )
    ranked = {
        action: _destinations(routes, values, layout, prior_target)
        for action, routes in options.items()
    }
    chosen = max(choices, key=lambda a: (ranked[a][0], a is ordinary, -a.target))
    _, primary, backup = ranked[chosen]
    if primary is None:
        return OpeningRoadPlan(chosen)
    return OpeningRoadPlan(
        chosen,
        primary.site,
        primary.connector,
        alternate_target=backup.site if backup else None,
        alternate_connector=backup.connector if backup else None,
    )
