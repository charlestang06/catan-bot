"""Frozen public preferences for post-setup routing and the first settlement."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .contracts import Action, Observation
from .joint_strategy import STRATEGIES, first_placement
from .opening_portfolios import FEATURE_NAMES as OPENING_FEATURES
from .opening_portfolios import opening_features
from .opening_position_value import FEATURE_NAMES as PLACEMENT_FEATURES
from .opening_position_value import opening_slate, setup_stage

SCHEMA = "colonist-rl.joint-opening-router/1"
SETUP_FEATURES = (
    "production",
    "road_resources",
    "city_resources",
    "development_resources",
    "joint_development",
    "port_supply",
    "settlement_access",
    "two_road_trail",
    "rival_road_resources",
    "rival_development_resources",
)
FIRST_FEATURES = (
    "recipe_score",
    "roll_8_affordable_buy_development_card",
    "roll_8_affordable_build_city",
    "roll_8_affordable_build_settlement",
    "port_production",
    "complementary_pair",
)
SETUP_RIDGE = 1.0
FIRST_RIDGE = 1.0
_SETUP_INDICES = tuple(OPENING_FEATURES.index(feature) for feature in SETUP_FEATURES)
_FIRST_INDICES = tuple(PLACEMENT_FEATURES.index(feature) for feature in FIRST_FEATURES[1:])


def setup_features(view: Observation) -> tuple[float, ...]:
    """Use the completed public setup and its road and production geometry."""
    full = opening_features(view)
    return tuple(full[i] for i in _SETUP_INDICES)


def first_features(view: Observation, incumbent: Action, recipe: Action) -> tuple[float, ...]:
    """Return the recipe nominee's feature advantage on the exact first menu."""
    if setup_stage(view) != 1:
        raise ValueError("first placement features require the first settlement menu")
    slate = opening_slate(view, incumbent)
    raw, option = slate[0], next((entry for entry in slate if entry.action is recipe), None)
    if option is None:
        raise ValueError("recipe action was outside the original opening slate")
    return (
        option.recipe_score - raw.recipe_score,
        *(option.features[i] - raw.features[i] for i in _FIRST_INDICES),
    )


@dataclass(frozen=True)
class Preference:
    """Ridge prediction of a paired outcome difference, in original feature units."""

    intercept: float
    coefficients: tuple[float, ...]

    def value(self, features: tuple[float, ...]) -> float:
        return self.intercept + sum(x * w for x, w in zip(features, self.coefficients, strict=True))


def fit_preference(openings, differences, *, strength, weights=None) -> Preference:
    """Fit a weighted intercept and ridge on standardized public differences."""
    x = np.asarray(openings, dtype=float)
    y = np.asarray(differences, dtype=float)
    samples = len(y)
    w = np.ones(samples) if weights is None else np.asarray(weights, dtype=float)
    if (
        x.ndim != 2
        or samples < 1
        or y.shape != (len(x),)
        or w.shape != y.shape
        or not np.all(np.isfinite(x))
        or not np.all(np.isfinite(y))
        or not np.all(np.isfinite(w) & (w > 0))
        or not math.isfinite(strength)
        or strength <= 0
    ):
        raise ValueError(
            "ridge fit requires aligned finite examples, positive weights and strength"
        )
    w = w / w.sum()
    center, bias = w @ x, w @ y
    centered = x - center
    scale = np.maximum(0.05, np.sqrt(w @ (centered**2)))
    z = centered / scale
    gram = (z.T * w) @ z
    signal = z.T @ (w * (y - bias))
    coef = np.linalg.solve(gram + strength * np.eye(x.shape[1]), signal) / scale
    return Preference(float(bias - center @ coef), tuple(coef.tolist()))


@dataclass(frozen=True)
class JointOpeningBundle:
    """Route a completed setup and optionally replace the first setup settlement."""

    setup: Preference
    first: Preference

    def __post_init__(self):
        for model, features in ((self.setup, SETUP_FEATURES), (self.first, FIRST_FEATURES)):
            if len(model.coefficients) != len(features) or not all(
                math.isfinite(c) for c in (model.intercept, *model.coefficients)
            ):
                raise ValueError("invalid frozen feature coefficients")

    def choose_setup(self, view: Observation) -> str:
        return self.setup_goal(setup_features(view))

    def setup_goal(self, features: tuple[float, ...]) -> str:
        return STRATEGIES[int(self.setup.value(features) > 0)]

    def first_mode(self, features: tuple[float, ...]) -> str:
        return "recipe" if self.first.value(features) > 0 else "raw"

    def choose_first(self, view: Observation, incumbent: Action) -> Action:
        if not any(a is incumbent for a in view.legal_actions):
            raise ValueError("first settlement requires the original incumbent action")
        if setup_stage(view) == 1:
            recipe = first_placement(view, incumbent, "recipe")
            if recipe is not incumbent:
                x = first_features(view, incumbent, recipe)
                if self.first_mode(x) == "recipe":
                    return recipe
        return incumbent

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "setup_features": list(SETUP_FEATURES),
            "first_features": list(FIRST_FEATURES),
            "setup": asdict(self.setup),
            "first": asdict(self.first),
        }

    @classmethod
    def load(cls, path: str | Path) -> JointOpeningBundle:
        data = json.loads(Path(path).read_text())
        if data.get("schema") != SCHEMA or any(
            data.get(key) != list(features)
            for key, features in (
                ("setup_features", SETUP_FEATURES),
                ("first_features", FIRST_FEATURES),
            )
        ):
            raise ValueError("frozen opening model schema or feature order mismatch")

        def preference(key):
            row = data[key]
            return Preference(float(row["intercept"]), tuple(map(float, row["coefficients"])))

        return cls(preference("setup"), preference("first"))
