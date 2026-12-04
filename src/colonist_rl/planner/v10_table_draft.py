"""Compare observed setup choices after simulating the other seats' pinned neural drafts."""

from dataclasses import replace

import numpy as np
import torch

from ..contracts import ZERO, Action, Building, Road
from ..settlement_sites import settlement_exclusion
from .opening_position_value import setup_stage
from .road_plan_value import ROLLS, board_production, maritime_ratios
from .v9_draft import _neural
from .v9_learned import features
from .v9_neural_value import score_features

_SNAKE = (0, 1, 2, 3, 3, 2, 1, 0)
_CITY = np.array([0, 0, 0, 2, 3])
_CARD = np.array([0, 0, 1, 1, 1])
_EXPANSION = np.array([2, 2, 1, 1, 0])


def _road(view, site, buildings, roads):
    """Point the projected road toward a high-production open site two edges away."""
    layout = board_production(view.board)
    occupied = {r.edge for r in roads}
    blocked = settlement_exclusion(view.board, buildings)
    edges = layout.edges_by_neighbor
    options = [(middle, edge) for middle, edge in edges[site].items() if edge not in occupied]

    def score(option):
        middle, _ = option
        available = [
            target
            for target, edge in edges[middle].items()
            if target not in blocked and edge not in occupied
        ]
        return max((layout.pips[target].sum() for target in available), default=0)

    return max(options, key=score)[1]


def _project(view, forced, *, use_neural=True):
    """Public settlement sequence with approximate roads; future actors have no pre-grant cards."""
    seats = len(view.players)
    start = len(view.buildings)
    order = tuple((view.player_id - _SNAKE[start] + s) % seats for s in _SNAKE)
    buildings = view.buildings
    roads = view.roads
    projected = []
    for index in range(start, len(order)):
        actor = order[index]
        if index == start:
            site = forced.target
        else:
            blocked = settlement_exclusion(view.board, buildings)
            menu = tuple(
                Action("BUILD_SETTLEMENT", target=s)
                for s in range(len(view.board.vertices))
                if s not in blocked
            )
            if not menu:
                return None
            if use_neural:
                future = replace(
                    view,
                    player_id=actor,
                    hand=ZERO,
                    development=(0,) * 5,
                    context=replace(view.context, actor=actor, turn_owner=actor),
                    roads=roads,
                    buildings=buildings,
                    legal_actions=menu,
                )
                with torch.inference_mode():
                    site = menu[int(_neural()(future).logits.argmax())].target
            else:
                pips = board_production(view.board).pips
                site = max(menu, key=lambda move: pips[move.target].sum()).target
        buildings = (*buildings, Building(site, actor))
        roads = (*roads, Road(_road(view, site, buildings, roads), actor))
        projected.append((actor, site))
    return buildings, roads, projected


def _after_purchase(hands, cost, ratios):
    """Exchange integer surpluses at the seat's actual ports, reserving the recipe and its grant."""
    diff = hands - cost
    missing = np.maximum(-diff, 0).sum(axis=1)
    paid = np.maximum(diff, 0)
    for resource in np.argsort(ratios + np.array([0.0, 0.001, 0.002, 0.003, 0.004])):
        exchanges = np.minimum(paid[:, resource] // ratios[resource], missing)
        paid[:, resource] -= exchanges * ratios[resource]
        missing -= exchanges
    return missing == 0, paid


def _grants(view, seat, homes):
    production = board_production(view.board).by_site_and_roll
    if sum(b.owner == seat for b in view.buildings) < 2:
        # A future projected second pick is appended after the first.
        return [production[homes[-1]].sum(axis=0)]
    player = next(p for p in view.players if p.player_id == seat)
    for belief in view.beliefs:
        if (
            belief.player_id == seat
            and belief.lower == belief.upper
            and sum(belief.lower) == player.resource_count
        ):
            return [np.asarray(belief.lower)]
    # With no exact observer ledger, spatial order has no chronological meaning.
    possible = [production[v].sum(axis=0) for v in homes]
    return [grant for grant in possible if sum(grant) == player.resource_count] or possible


def _seat_value(view, seat, buildings, roads, blocked):
    board = board_production(view.board)
    homes = [b.vertex for b in buildings if b.owner == seat]
    pips = board.pips[homes].sum(axis=0)
    ratios = maritime_ratios(board.ports, homes)
    tips = {v for r in roads if r.owner == seat for v in view.board.edges[r.edge] if v not in homes}
    occupied = {r.edge for r in roads}
    extensions = {
        v
        for tip in tips
        for v, edge in board.edges_by_neighbor[tip].items()
        if edge not in occupied and v not in blocked
    }
    # Branch on one investment after eight or sixteen public rolls. Both horizons share dice.
    by_roll = board.by_site_and_roll[homes].sum(axis=0)
    cumulative = np.cumsum(by_roll[ROLLS[:, :16]], axis=1)
    hands = np.concatenate(
        [(cumulative[:, [7, 15]] + grant).reshape(-1, 5) for grant in _grants(view, seat, homes)]
    )
    n = len(hands)

    def value(income, hand, points=2, sites=2, cities=0, cards=0, ports=ratios):
        design = features(
            np.full(n, points),
            np.full(n, cards),
            np.zeros(n),
            np.zeros(n),
            np.zeros(n),
            np.full(n, 1),
            np.full(n, False),
            np.full(n, sites),
            np.full(n, cities),
            hand,
            np.broadcast_to(income / 36, hand.shape),
            ports,
            np.full(n, 12),
        )
        return score_features(design)

    best = value(pips, hands)
    can, paid = _after_purchase(hands, _CITY, ratios)
    for home in homes:
        best = np.maximum(
            best, np.where(can, value(pips + board.pips[home], paid, 3, 1, 1), -np.inf)
        )
    can, paid = _after_purchase(hands, _CARD, ratios)
    best = np.maximum(best, np.where(can, value(pips, paid, cards=1), -np.inf))
    if extensions:
        can, paid = _after_purchase(hands, _EXPANSION, ratios)
        for vertex in extensions:
            ports = maritime_ratios(board.ports, (*homes, vertex))
            best = np.maximum(
                best,
                np.where(can, value(pips + board.pips[vertex], paid, 3, 3, ports=ports), -np.inf),
            )
    return float(best.mean())


def _table_value(view, projection):
    buildings, roads, _ = projection
    blocked = settlement_exclusion(view.board, buildings)
    scores = np.array([_seat_value(view, seat, buildings, roads, blocked) for seat in range(4)])
    rivals = np.delete(scores, view.player_id)
    # Change in focal log odds against a three-player field.
    return float(scores[view.player_id] - np.logaddexp.reduce(rivals))


def choose_table_draft(view, incumbent):
    """Reconsider near-neural settlement choices only when a complete draft improves focal odds."""
    if (
        setup_stage(view) is None
        or len(view.legal_actions) < 2
        or len(view.players) != 4
        or len(view.buildings) >= 8
    ):
        return incumbent
    with torch.inference_mode():
        logits = _neural()(view).logits.numpy()
    order = np.argsort(-logits, kind="stable")
    candidates = [incumbent]
    for index in order[:4]:
        action = view.legal_actions[index]
        if action != incumbent and logits[index] >= logits[order[0]] - 5:
            candidates.append(action)
    if len(candidates) == 1:
        return incumbent
    best = incumbent
    incumbent_projection = _project(view, incumbent)
    if incumbent_projection is None:
        return incumbent
    highest = _table_value(view, incumbent_projection) + 0.06
    for action in candidates[1:]:
        projection = _project(view, action)
        if projection is not None:
            score = _table_value(view, projection)
            if score > highest:
                highest, best = score, action
    return best
