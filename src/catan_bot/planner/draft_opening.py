"""Scarcity-aware snake draft and early city saving for a standard four-player game."""

from __future__ import annotations

from math import exp

from ..board import BoardSpec, RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Building, Observation
from ..settlement_sites import settlement_exclusion
from .opening_position_value import OpeningCandidate, opening_slate, setup_stage

_STANDARD = RulesConfig.standard()


def _site_pips(board: BoardSpec) -> list[list[int]]:
    production = [[0] * len(RESOURCES) for _ in board.vertices]
    for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
        if tile.number and tile.resource in RESOURCES:
            resource = RESOURCES.index(tile.resource)
            for vertex in vertices:
                production[vertex][resource] += 6 - abs(7 - tile.number)
    return production


# Frozen logistic fit from tournament-return-survival/run.py (70 development boards).
_RETURN_WEIGHTS = (
    7.051177808023472, 0.5514507329213171, -0.12662355349099216, 1.44440923058414,
    -0.2698991592202686, -0.31084549012827495, -0.503858742202857, 0.24296233211655,
)


def _return_probability(seat, greedy_survivor, strength, strongest_threat, threat_count, port):
    features = (1, seat, seat == 1, greedy_survivor, strength, strongest_threat, threat_count, port)
    logit = sum(x * w for x, w in zip(features, _RETURN_WEIGHTS, strict=True))
    return 1 / (1 + exp(-logit))


def _settlement(
    view: Observation, incumbent: Action, stage: int, return_survival: bool
) -> Action:
    board = view.board
    pips = _site_pips(board)
    totals = list(map(sum, zip(*pips, strict=True)))
    average = sum(totals) / len(RESOURCES)
    scarcity = [average / max(1, total) for total in totals]
    weighted = [sum(n * weight for n, weight in zip(site, scarcity)) for site in pips]
    rival_scores = [sum(site) + 0.22 * weight for site, weight in zip(pips, weighted)]
    sites = {action.target for action in view.legal_actions}

    exclusion = [{v} for v in range(len(board.vertices))]
    for a, b in board.edges:
        exclusion[a].add(b)
        exclusion[b].add(a)
    ports = {v for port in board.ports for v in port.vertices}

    def pair_quality(first: int, second: int) -> int:
        coverage = sum(a + b > 0 for a, b in zip(pips[first], pips[second]))
        return sum(pips[second]) + 2 * coverage

    def score(option: OpeningCandidate) -> float:
        site = option.action.target
        complement = 0.0
        if stage == 1 and not return_survival:
            # The original snake-draft policy projects the opponents' greedy picks.
            blocked = settlement_exclusion(board, (*view.buildings, Building(site, view.player_id)))
            remaining = sites - blocked
            for _ in range(2 * (3 - view.player_id)):
                if not remaining:
                    break
                pick = max(remaining, key=rival_scores.__getitem__)
                remaining -= settlement_exclusion(board, (Building(pick, view.player_id),))
            complement = max((pair_quality(site, v) for v in remaining), default=0)
        elif stage == 1:
            legal = sites - exclusion[site]
            remaining = legal.copy()
            seat = view.player_id
            for _ in range(2 * (3 - seat)):
                if not remaining:
                    break
                pick = max(sorted(remaining, key=board.vertices.__getitem__),
                           key=rival_scores.__getitem__)
                remaining -= exclusion[pick]
            for v in legal:
                quality = pair_quality(site, v)
                if seat < 3:
                    threats = exclusion[v] & legal
                    quality *= _return_probability(
                        seat, v in remaining, rival_scores[v],
                        max(rival_scores[u] for u in threats), len(threats), v in ports,
                    )
                complement = max(complement, quality)
        return option.recipe_score + 0.38 * complement + 0.15 * weighted[site]

    return max(opening_slate(view, incumbent, start_from_recipe=True), key=score).action


def _road(view: Observation) -> Action:
    board = view.board
    owned = {b.vertex for b in view.buildings if b.owner == view.player_id}
    blocked = settlement_exclusion(board, view.buildings)
    pips = list(map(sum, _site_pips(board)))

    def score(action: Action) -> float:
        edge = board.edges[action.target]
        tip = next((v for v in edge if v not in owned), edge[0])
        sites = {v for e in board.edges if tip in e for v in e if v != tip and v not in blocked}
        return max((pips[v] for v in sites), default=0) + 0.3 * len(sites)

    return max(view.legal_actions, key=score)


def draft_placement(
    view: Observation, incumbent: Action, *, return_survival: bool = False
) -> Action:
    stage = setup_stage(view)
    if stage is not None:
        return _settlement(view, incumbent, stage, return_survival)
    if view.context.kind == "BUILD_INITIAL_ROAD" and view.rules == _STANDARD:
        return _road(view)
    return incumbent


class EarlyCitySaving:
    """Track the tested saving window from the player's observed post-roll turns."""

    def __init__(self):
        self.turns: set[int] = set()
        self.finished = False

    def choose(self, view: Observation, incumbent: Action) -> Action:
        if self.finished or view.context.kind in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            return incumbent
        own = [b for b in view.buildings if b.owner == view.player_id]
        if len(own) > 2 or any(b.level == 2 for b in own) or view.rules != _STANDARD:
            self.finished = True
            return incumbent
        if view.context.has_rolled:
            self.turns.add(view.context.turn_number)
        if len(self.turns) > 5:
            self.finished = True
            return incumbent
        if incumbent.kind == "BUY_DEVELOPMENT_CARD" and view.own_victory_points < 7:
            cost = PUBLIC_BUILD_COSTS["BUILD_CITY"]
            missing = sum(max(0, need - held) for need, held in zip(cost, view.hand, strict=True))
            if missing in (1, 2):
                return next(
                    (action for action in view.legal_actions if action.kind == "END_TURN"),
                    incumbent,
                )
        return incumbent
