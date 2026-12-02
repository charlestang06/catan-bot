"""A frozen ranker for exact second-settlement alternatives."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .contracts import Action, Observation
from .joint_opening_router import fit_preference
from .opening_position_value import FEATURE_NAMES, OpeningCandidate, opening_slate, setup_stage

SCHEMA = "colonist-rl.second-placement/1"
FEATURES = (
    "recipe_score",
    "resource_coverage",
    "peak_roll_share",
    "port_production",
    "frontier_pips",
    "roll_8_affordable_build_road",
    "roll_8_affordable_build_settlement",
    "roll_8_affordable_buy_development_card",
    "roll_8_affordable_build_city",
)
RIDGE = 1.0
CHANGED_FIRST_WEIGHT = 2.0
MARGIN = 0.015
_INDICES = tuple(FEATURE_NAMES.index(feature) for feature in FEATURES[1:])


def candidate_features(candidate: OpeningCandidate) -> tuple[float, ...]:
    return (candidate.recipe_score, *(candidate.features[i] for i in _INDICES))


@dataclass(frozen=True)
class SecondPlacementModel:
    """Rank the public opening slate while preserving the incumbent near a tie."""

    coefficients: tuple[float, ...]

    def __post_init__(self):
        if len(self.coefficients) != len(FEATURES) or not all(
            math.isfinite(value) for value in self.coefficients
        ):
            raise ValueError("invalid frozen second-placement coefficients")

    def value(self, row: tuple[float, ...]) -> float:
        return sum(x * w for x, w in zip(row, self.coefficients, strict=True))

    def best_index(self, rows) -> int:
        scores = [self.value(row) for row in rows]
        best = max(range(len(scores)), key=scores.__getitem__)
        return best if scores[best] > scores[0] + MARGIN else 0

    def choose(self, view: Observation, incumbent: Action) -> Action:
        if setup_stage(view) != 2:
            return incumbent
        slate = opening_slate(view, incumbent)
        return slate[self.best_index(map(candidate_features, slate))].action

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "features": list(FEATURES),
            "coefficients": self.coefficients,
            "margin": MARGIN,
        }

    @classmethod
    def load(cls, path: str | Path) -> SecondPlacementModel:
        data = json.loads(Path(path).read_text())
        if (
            data.get("schema") != SCHEMA
            or data.get("features") != list(FEATURES)
            or data.get("margin") != MARGIN
        ):
            raise ValueError("frozen second-placement schema, feature order or margin mismatch")
        return cls(tuple(map(float, data["coefficients"])))


def fit_second_placement(groups) -> SecondPlacementModel:
    """Fit differences within menus and weight real recipe-first changes twice."""
    rows, outcomes, weights = [], [], []
    for first_changed, features, labels in groups:
        x, y = np.asarray(features, dtype=float), np.asarray(labels, dtype=float)
        if x.ndim != 2 or x.shape[1] != len(FEATURES) or len(x) < 2 or y.shape != (len(x),):
            raise ValueError("need aligned nominee features and labels within every menu")
        rows.extend(x - x.mean(axis=0))
        outcomes.extend(y - y.mean())
        menu_weight = CHANGED_FIRST_WEIGHT if first_changed else 1.0
        weights.extend([menu_weight / len(x)] * len(x))
    fit = fit_preference(rows, outcomes, strength=RIDGE, weights=weights)
    return SecondPlacementModel(fit.coefficients)
