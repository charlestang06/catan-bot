"""Rank exact legal victims after the parent has already chosen a robber tile."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ..contracts import RESOURCES, Action, Observation
from ..incoming_trade_risk import _bounded_hands
from ..race_ssl import _covers, _geometry_recipes

MARGIN = 0.10


@dataclass(frozen=True)
class VictimScore:
    victim: int
    own_progress: float
    disruption: float
    production_pips: int
    visible_vp: int
    total: float


@dataclass(frozen=True)
class VictimDecision:
    action: Action
    scores: tuple[VictimScore, ...]


def _gap(hand, recipes):
    return min((sum(max(0, n - h) for n, h in zip(cost, hand)) for cost in recipes), default=0)


def _holdings(view, rival, beliefs):
    belief = beliefs.get(rival.player_id)
    lower = belief.lower if belief else (0,) * len(RESOURCES)
    upper = tuple(
        min(
            belief.upper[i] if belief else supply,
            rival.resource_count,
            supply
            - view.hand[i]
            - sum(
                b.lower[i]
                for seat, b in beliefs.items()
                if seat not in (view.player_id, rival.player_id)
            ),
        )
        for i, supply in enumerate(view.rules.bank_resources)
    )
    samples = _bounded_hands(lower, upper, rival.resource_count)
    if not samples:
        return (), ()
    estimates = (
        tuple(max(lo, min(hi, n)) for n, lo, hi in zip(belief.expected, lower, upper))
        if belief
        else tuple(sum(hand[i] for hand in samples) / len(samples) for i in range(5))
    )
    total = sum(estimates)
    probabilities = tuple(n / total for n in estimates) if total > 0 else ()
    return samples, probabilities


def _disruption(samples, costs, total):
    removed = 0
    for hand in samples:
        funded = tuple(cost for cost in costs if _covers(hand, cost))
        if funded:
            # The card breaks every funded recipe only when each needs all held copies.
            removed += sum(
                n for i, n in enumerate(hand) if n and all(cost[i] == n for cost in funded)
            )
    return removed / (len(samples) * total)


def _production(view, blocked_tile):
    by_vertex = {b.vertex: b for b in view.buildings}
    total = Counter()
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if tile.number and tile.id != blocked_tile:
            for v in vertices:
                if (building := by_vertex.get(v)) is not None:
                    total[building.owner] += (6 - abs(7 - tile.number)) * building.level
    return total


def select_victim(view: Observation, baseline: Action) -> VictimDecision | None:
    """Preserve the tile and choose only among its legal, nonempty steal partners."""
    if (
        baseline.kind != "MOVE_ROBBER"
        or baseline.partner is None
        or view.context.kind != "MOVE_ROBBER"
        or not any(a is baseline for a in view.legal_actions)
    ):
        return None
    players = {p.player_id: p for p in view.players}
    candidates = tuple(
        a
        for a in view.legal_actions
        if a.kind == baseline.kind
        and a.target == baseline.target
        and a.partner in players
        and a.partner != view.player_id
        and players[a.partner].resource_count > 0
    )
    if len(candidates) < 2 or not any(a is baseline for a in candidates):
        return None

    recipes = _geometry_recipes(view, view.player_id)
    before = _gap(view.hand, recipes)
    gains = tuple(
        (1.0 if before == 1 else 0.25 if before == 2 else 0.0)
        * (_gap(tuple(h + (i == j) for j, h in enumerate(view.hand)), recipes) < before)
        for i in range(len(RESOURCES))
    )
    beliefs = {b.player_id: b for b in view.beliefs}
    production = _production(view, baseline.target)
    target = view.rules.victory_points
    scores = []
    for action in candidates:
        rival = players[action.partner]
        samples, probabilities = _holdings(view, rival, beliefs)
        if not probabilities:
            return None
        own = sum(p * gain for p, gain in zip(probabilities, gains))
        broken = _disruption(
            samples, _geometry_recipes(view, rival.player_id), rival.resource_count
        )
        pips, vp = production[rival.player_id], rival.victory_points
        threat = 0.06 * vp + 0.20 * min(pips / 48, 1) + 0.15 * (vp >= target - 2)
        score = own + (0.5 + vp / target) * broken + threat
        scores.append(VictimScore(rival.player_id, own, broken, pips, vp, score))

    best = max(range(len(candidates)), key=lambda i: scores[i].total)
    initial = next(i for i, action in enumerate(candidates) if action is baseline)
    action = candidates[best] if scores[best].total - scores[initial].total >= MARGIN else baseline
    return VictimDecision(action, tuple(scores))
