"""Sequential funding forecasts for the read-only public strategy panel."""

from dataclasses import dataclass, replace

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Building, Observation, Road
from ..settlement_sites import connectable_road_edges, connected_settlement_sites
from .race_to_ten import _trail_length
from .road_plan_value import ROLLS, board_production
from .v9_planning import AWARD, CITY, ROAD, SITE, Plan, board_goals

HORIZON = 6
_FOLLOW_UP_LIMIT = 8


@dataclass(frozen=True)
class Funding:
    within_horizon: int
    samples: int
    majority_turn: int | None
    by_majority_turn: int | None


@dataclass(frozen=True)
class StrategyForecast:
    steps: tuple[Action, ...]
    funding: tuple[Funding, ...]
    follow_up: Plan | None = None
    both: Funding | None = None


def project_steps(view: Observation, plan: Plan) -> tuple[Action, ...]:
    """Order a project's exact road edges so each is legal when built."""
    if len(plan.path) != plan.roads:
        return ()
    roads = view.roads
    remaining = list(plan.path)
    steps = []
    while remaining:
        connected = connectable_road_edges(view.board, view.buildings, roads, view.player_id)
        edge = next((edge for edge in remaining if edge in connected), None)
        if edge is None:
            return ()
        steps.append(Action(ROAD, target=edge))
        roads = (*roads, Road(edge, view.player_id))
        remaining.remove(edge)
    if plan.kind == SITE and plan.target not in connected_settlement_sites(
        view.board, view.buildings, roads, view.player_id
    ):
        return ()
    if plan.kind != AWARD:
        steps.append(Action(plan.kind, target=plan.target))
    return tuple(steps)


def _after_project(view, plan, steps):
    owner = view.player_id
    roads = (*view.roads, *(Road(step.target, owner) for step in steps if step.kind == ROAD))
    buildings = view.buildings
    if plan.kind == SITE:
        buildings = (*buildings, Building(plan.target, owner, 1))
    elif plan.kind == CITY:
        buildings = tuple(
            replace(b, level=2) if b.owner == owner and b.vertex == plan.target else b for b in buildings
        )
    lengths = {
        p.player_id: _trail_length(
            tuple(view.board.edges[road.edge] for road in roads if road.owner == p.player_id),
            frozenset(b.vertex for b in buildings if b.owner != p.player_id),
        )
        for p in view.players
    }
    longest = max(lengths.values())
    leaders = [seat for seat, length in lengths.items() if length == longest]
    holder = next((p.player_id for p in view.players if p.has_longest_road), None)
    winner = None
    if longest >= 5:
        winner = leaders[0] if len(leaders) == 1 else holder if holder in leaders else None
    players = tuple(
        replace(
            p,
            victory_points=p.victory_points + int(p.player_id == winner) * 2 - int(p.has_longest_road) * 2
            + int(p.player_id == owner and plan.kind != AWARD),
            longest_road=lengths[p.player_id],
            has_longest_road=p.player_id == winner,
            **({
                "roads_left": p.roads_left - plan.roads,
                "settlements_left": p.settlements_left - int(plan.kind == SITE) + int(plan.kind == CITY),
                "cities_left": p.cities_left - int(plan.kind == CITY),
            } if p.player_id == owner else {}),
        ) for p in view.players
    )
    return replace(view, buildings=buildings, roads=roads, players=players)


def _income(view, rolls):
    """Four public production rolls per future own turn, with the current robber until a seven."""
    board = board_production(view.board)
    production = np.zeros((13, 5), dtype=int)
    loss = np.zeros_like(production)
    robber = view.board.tiles[view.robber_tile]
    for piece in view.buildings:
        if piece.owner != view.player_id:
            continue
        production += piece.level * board.by_site_and_roll[piece.vertex]
        if robber.number and piece.vertex in view.board.tile_vertices[robber.id]:
            loss[robber.number, RESOURCES.index(robber.resource)] += piece.level
    blocked = np.cumsum(rolls == 7, axis=1) == 0
    income = production[rolls] - loss[rolls] * blocked[:, :, None]
    return income.reshape(len(rolls), -1, 4, 5).sum(axis=2)


def _timing(starting_hand, first, second, initial_income, later_income):
    counts, horizon, resources = initial_income.shape
    hand = np.broadcast_to(starting_hand, (counts, resources)).copy()
    steps = (*first, *second)
    completion = np.full((counts, len(steps)), horizon + 1)
    for turn in range(horizon + 1):
        if turn:
            finished_first = completion[:, len(first) - 1] < turn
            hand += np.where(finished_first[:, None], later_income[:, turn - 1], initial_income[:, turn - 1])
        for index, step in enumerate(steps):
            cost = PUBLIC_BUILD_COSTS[step.kind]
            ready = (completion[:, index] > horizon) & (hand >= cost).all(axis=1)
            if index:
                ready &= completion[:, index - 1] <= turn
            hand[ready] -= cost
            completion[ready, index] = turn
    return completion


def _summary(times, horizon):
    median = int(np.sort(times)[len(times) // 2])
    return Funding(
        int(np.count_nonzero(times <= horizon)),
        len(times),
        median if median <= horizon else None,
        int(np.count_nonzero(times <= median)) if median <= horizon else None,
    )


def forecast_strategy(view: Observation, plan: Plan) -> StrategyForecast:
    """Follow each build, then rank a second project using the changed board and remaining cards."""
    steps = project_steps(view, plan)
    if not steps:
        return StrategyForecast((), ())
    rolls = ROLLS[:, :4 * HORIZON]
    initial_income = _income(view, rolls)
    primary = _timing(view.hand, steps, (), initial_income, initial_income)
    funding = tuple(_summary(times, HORIZON) for times in primary.T)
    if not funding[-1].within_horizon:
        return StrategyForecast(steps, funding)
    future = _after_project(view, plan, steps)
    if future.own_victory_points >= view.rules.victory_points:
        return StrategyForecast(steps, funding)

    # Keep one route per destination, with preference for cheaper projects.
    candidates = {}
    for candidate in sorted(board_goals(future), key=lambda goal: (-goal.payoff, goal.roads)):
        candidates.setdefault((candidate.kind, candidate.target), candidate)
    later_income = _income(future, rolls)
    ranked = []
    for candidate in list(candidates.values())[:_FOLLOW_UP_LIMIT]:
        following = project_steps(future, candidate)
        if not following:
            continue
        times = _timing(view.hand, steps, following, initial_income, later_income)[:, -1]
        discount = np.where(times <= HORIZON, 0.85 ** times, 0.0).mean()
        if discount:
            ranked.append((float(discount) * candidate.payoff, candidate, _summary(times, HORIZON)))
    if ranked:
        _, following, both = max(ranked, key=lambda result: result[0])
        return StrategyForecast(steps, funding, following, both)
    return StrategyForecast(steps, funding)
