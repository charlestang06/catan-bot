"""Public second-settlement candidate values; no simulator or hidden state inputs."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, replace
from pathlib import Path

from .board import RulesConfig
from .contracts import RESOURCES, Action, Observation, TradeOffer
from .public_turn_planner import PublicTurnPlannerPolicy, TurnPlan

_H_WEIGHTS = (1.0, 1.05, 0.85, 1.4, 1.25)

FEATURE_COLUMNS = tuple(
    f"{group}_{resource}"
    for group in (
        "candidate_pips",
        "combined_pips",
        "starting",
        "board_pips",
        "opponent_pips",
        "port_ratio",
        "relative_opp_share",
        "scarcity_pips",
        "port_match",
        "seat_candidate_pips",
    )
    for resource in RESOURCES
) + (
    "candidate_h_score",
    "remaining_best_h_score",
    "own_expansion_best_h_score",
    "city_pair_balance",
    "seat_position",
    "pick_slot",
)


def public_features(view: Observation, action: Action) -> tuple[float, ...]:
    """Encode a legal second setup settlement from exactly this public view."""
    own = [building for building in view.buildings if building.owner == view.player_id]
    if (
        view.rules != RulesConfig.standard()
        or len(view.players) != 4
        or view.context.kind != "BUILD_INITIAL_SETTLEMENT"
        or view.context.actor != view.player_id
        or len(view.buildings) not in range(4, 8)
        or len(own) != 1
        or own[0].level != 1
        or action.kind != "BUILD_SETTLEMENT"
        or not any(action is legal for legal in view.legal_actions)
        or action.target is None
        or not 0 <= action.target < len(view.board.vertices)
    ):
        raise ValueError("a current legal second-settlement root is required")
    tile_pips = [0] * 5
    candidate_pips = [0] * 5
    first_pips = [0] * 5
    starting = [0] * 5
    opponent_pips = [0] * 5
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if not tile.number or tile.resource not in RESOURCES:
            continue
        index = RESOURCES.index(tile.resource)
        pip = 6 - abs(7 - tile.number)
        tile_pips[index] += pip
        if action.target in vertices:
            candidate_pips[index] += pip
            starting[index] += 1
        if own[0].vertex in vertices:
            first_pips[index] += pip
        opponent_pips[index] += pip * sum(
            building.level
            for building in view.buildings
            if building.owner != view.player_id and building.vertex in vertices
        )
    combined = [a + b for a, b in zip(candidate_pips, first_pips, strict=True)]
    owned_vertices = {own[0].vertex, action.target}
    ratios = [4] * 5
    for port in view.board.ports:
        if not owned_vertices.intersection(port.vertices):
            continue
        for index, resource in enumerate(RESOURCES):
            if port.resource in (None, resource):
                ratios[index] = min(ratios[index], port.ratio)
    relative = [
        own_pips / (1 + opponent)
        for own_pips, opponent in zip(combined, opponent_pips, strict=True)
    ]
    scarcity = [pips / (1 + total) for pips, total in zip(candidate_pips, tile_pips, strict=True)]
    port_match = [pips * (4 - ratio) for pips, ratio in zip(combined, ratios, strict=True)]
    seat_candidate = [pips * view.player_id / 3 for pips in candidate_pips]
    neighbors = [set() for _ in view.board.vertices]
    for left, right in view.board.edges:
        neighbors[left].add(right)
        neighbors[right].add(left)
    occupied = {building.vertex for building in view.buildings} | {action.target}
    excluded = occupied | {neighbor for vertex in occupied for neighbor in neighbors[vertex]}
    remaining = set(range(len(view.board.vertices))) - excluded

    def h_score(vertex: int) -> float:
        local = [0] * 5
        for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
            if tile.number and tile.resource in RESOURCES and vertex in vertices:
                local[RESOURCES.index(tile.resource)] += 6 - abs(7 - tile.number)
        return sum(pip * weight for pip, weight in zip(local, _H_WEIGHTS, strict=True)) + (
            1.4 * sum(pip > 0 for pip in local)
        )

    reachable = {own[0].vertex, action.target}
    frontier = reachable.copy()
    enemy_vertices = {
        building.vertex for building in view.buildings if building.owner != view.player_id
    }
    for _ in range(2):
        frontier = {
            neighbor
            for vertex in frontier
            if vertex not in enemy_vertices
            for neighbor in neighbors[vertex]
        } - reachable
        reachable.update(frontier)
    scalars = (
        h_score(action.target),
        max((h_score(vertex) for vertex in remaining), default=0.0),
        max((h_score(vertex) for vertex in remaining & reachable), default=0.0),
        min(combined[3] / 2, combined[4] / 3),
        view.player_id / 3,
        len(view.buildings),
    )
    return tuple(
        float(value)
        for group in (
            candidate_pips,
            combined,
            starting,
            tile_pips,
            opponent_pips,
            ratios,
            relative,
            scarcity,
            port_match,
            seat_candidate,
        )
        for value in group
    ) + tuple(float(value) for value in scalars)


def candidate_indices(view: Observation, raw_index: int, *, cap: int = 5) -> tuple[int, ...]:
    """Retain the exact raw root and four diverse public alternatives at most."""
    if type(raw_index) is not int or raw_index not in range(len(view.legal_actions)):
        raise ValueError("raw index must name a current legal action")
    if type(cap) is not int or cap not in range(1, 6):
        raise ValueError("candidate cap must be in 1..5")
    features = tuple(public_features(view, action) for action in view.legal_actions)

    def production(index: int) -> float:
        local = features[index][:5]
        return sum(value * weight for value, weight in zip(local, _H_WEIGHTS, strict=True)) + (
            1.4 * sum(value > 0 for value in local)
        )

    def order(index: int) -> tuple[float, int]:
        return production(index), -view.legal_actions[index].target

    ranked = sorted(range(len(features)), key=order, reverse=True)
    pool = set(ranked[:12])
    pool.add(raw_index)
    for resource in range(5):
        pool.add(
            max(range(len(features)), key=lambda index: (features[index][resource], *order(index)))
        )

    def distance(left: int, right: int) -> float:
        a, b = features[left], features[right]
        return (
            sum(abs(a[i] - b[i]) for i in range(5))
            + 3 * sum(abs(a[10 + i] - b[10 + i]) for i in range(5))
            + 2 * sum(abs(a[25 + i] - b[25 + i]) for i in range(5))
        )

    selected = [raw_index]
    while len(selected) < min(cap, len(pool)):
        next_index = max(
            pool.difference(selected),
            key=lambda index: (
                min(distance(index, chosen) for chosen in selected),
                *order(index),
            ),
        )
        selected.append(next_index)
    return tuple(selected)


@dataclass(frozen=True)
class FrozenSecondSettlementValue:
    """Fixed public linear heads; win coefficients are paired probability contrasts."""

    mean: tuple[float, ...]
    scale: tuple[float, ...]
    win_coef: tuple[float, ...]
    margin_coef: tuple[float, ...]

    def __post_init__(self) -> None:
        fields = (self.mean, self.scale, self.win_coef, self.margin_coef)
        if any(len(values) != len(FEATURE_COLUMNS) for values in fields):
            raise ValueError("opening value arrays must match the exact public columns")
        if any(not math.isfinite(value) for values in fields for value in values):
            raise ValueError("opening value arrays must be finite")
        if any(value <= 0 for value in self.scale):
            raise ValueError("opening value scales must be positive")

    def score(self, features: tuple[float, ...]) -> tuple[float, float]:
        if len(features) != len(FEATURE_COLUMNS) or any(
            not math.isfinite(value) for value in features
        ):
            raise ValueError("opening features must match the exact finite schema")
        z = tuple(
            (value - mean) / scale
            for value, mean, scale in zip(features, self.mean, self.scale, strict=True)
        )
        return (
            sum(weight * value for weight, value in zip(self.win_coef, z, strict=True)),
            sum(weight * value for weight, value in zip(self.margin_coef, z, strict=True)),
        )


class SecondSettlementOutcomePolicy:
    """Opt-in one-phase actor; every other action uses the exact raw planner."""

    def __init__(
        self,
        model: FrozenSecondSettlementValue,
        *,
        parent: PublicTurnPlannerPolicy | None = None,
        minimum_win_gain: float = 0.02,
    ):
        if not isinstance(model, FrozenSecondSettlementValue):
            raise TypeError("a frozen public opening value model is required")
        if not math.isfinite(minimum_win_gain) or not 0 <= minimum_win_gain < 1:
            raise ValueError("minimum win gain must be a finite probability contrast")
        self.model = model
        self.parent = parent or PublicTurnPlannerPolicy()
        self.minimum_win_gain = minimum_win_gain

    def plan(self, view: Observation) -> TurnPlan:
        base = self.parent.plan(view)
        if base.first_action is not view.legal_actions[base.root_index]:
            raise ValueError("parent lost current legal root identity")
        try:
            indices = candidate_indices(view, base.root_index)
        except ValueError:
            return base
        baseline = self.model.score(public_features(view, base.first_action))
        values = {
            index: self.model.score(public_features(view, view.legal_actions[index]))
            for index in indices
        }
        chosen = max(
            indices,
            key=lambda index: (
                values[index][0],
                values[index][1],
                -view.legal_actions[index].target,
            ),
        )
        if chosen == base.root_index or values[chosen][0] - baseline[0] <= self.minimum_win_gain:
            return base
        return replace(
            base,
            first_action=view.legal_actions[chosen],
            root_index=chosen,
            steps=(),
            score_before_micro=round(baseline[0] * 1_000_000),
            score_after_micro=round(values[chosen][0] * 1_000_000),
            nodes=0,
            geometry_visits=0,
            reason="second_settlement_outcome_value",
            search_stop="not_searched",
            search_diagnostics=None,
        )

    def act(self, view: Observation) -> Action:
        return self.plan(view).first_action

    def propose(self, view: Observation) -> TradeOffer | None:
        return self.parent.propose(view)


def load_frozen_model(path: str | Path, *, expected_sha256: str) -> FrozenSecondSettlementValue:
    """Load one source-bound public model and reject schema or byte drift."""
    if re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None:
        raise ValueError("expected SHA-256 must be a lowercase digest")
    source = Path(path).read_bytes()
    if hashlib.sha256(source).hexdigest() != expected_sha256:
        raise ValueError("opening model SHA-256 mismatch")

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate opening model key")
            result[key] = value
        return result

    try:
        bundle = json.loads(source, object_pairs_hook=unique_pairs)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("opening model must be valid JSON") from exc
    required = {
        "schema",
        "columns",
        "mean",
        "scale",
        "win_coef",
        "margin_coef",
        "train_data_sha256",
        "fit_seed",
        "regularization",
    }
    if type(bundle) is not dict or set(bundle) != required:
        raise ValueError("opening model fields mismatch")
    if bundle["schema"] != "second-settlement-outcome-linear/1":
        raise ValueError("opening model schema mismatch")
    if bundle["columns"] != list(FEATURE_COLUMNS):
        raise ValueError("opening model public columns mismatch")
    if (
        type(bundle["train_data_sha256"]) is not str
        or re.fullmatch(r"[0-9a-f]{64}", bundle["train_data_sha256"]) is None
        or type(bundle["fit_seed"]) is not int
        or type(bundle["regularization"]) not in (int, float)
        or bundle["regularization"] not in (1, 10, 100)
    ):
        raise ValueError("opening model provenance mismatch")
    arrays = []
    for name in ("mean", "scale", "win_coef", "margin_coef"):
        values = bundle[name]
        if type(values) is not list or any(type(value) not in (int, float) for value in values):
            raise ValueError("opening model coefficients must be numeric arrays")
        arrays.append(tuple(float(value) for value in values))
    return FrozenSecondSettlementValue(*arrays)
