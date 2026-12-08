"""A public strategy intervention lasting the current and next own turns."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from math import isfinite, sqrt
from pathlib import Path

from .consequences import PUBLIC_BUILD_COSTS
from .contracts import Action, Observation
from .joint_strategy import STRATEGIES, GuardedStrategy
from .midgame_router import has_winning_route, midgame_features, pivot_decision
from .race_ssl import NONE, nominate_contested_site, point_opportunity
from .strategy_controller import _missing

FEATURE_NAMES = (
    "into_knight_city",
    "point_action_gain",
    "newly_affordable",
    "contested_access_gain",
    "army_leverage_gain",
    "production_gain",
    "rival_pressure",
)
DURATION_OWN_TURNS = 2
COOLDOWN_OWN_TURNS = 2
DEADBAND = 0.06
_POINT_BUILDS = frozenset(("BUILD_CITY", "BUILD_SETTLEMENT"))
_ARMY_ACTIONS = frozenset(("PLAY_KNIGHT_CARD", "BUY_DEVELOPMENT_CARD"))
_EXPANSION_ACTIONS = frozenset(("BUILD_ROAD", "BUILD_SETTLEMENT", "MARITIME_TRADE"))
_FORMAT = "colonist-rl.short-pivot/1"


def other_strategy(incumbent: str) -> str:
    return STRATEGIES[1 - STRATEGIES.index(incumbent)]


@dataclass(frozen=True)
class Opportunity:
    parent: Action
    alternative: Action
    tags: tuple[str, ...]
    features: tuple[float, ...]


def _newly_affordable(view: Observation) -> bool:
    last_roll = next((e.sequence for e in reversed(view.events) if e.kind == "DICE_ROLL"), None)
    if last_roll is None:
        return False
    gain = tuple(
        sum(
            e.receive[i]
            for e in view.events
            if e.sequence == last_roll and e.kind == "ROLL" and e.recipient == view.player_id
        )
        for i in range(len(view.hand))
    )
    if not any(gain):
        return False
    before = tuple(max(0, n - g) for n, g in zip(view.hand, gain, strict=True))
    return any(
        a.kind in _POINT_BUILDS and _missing(before, PUBLIC_BUILD_COSTS[a.kind])
        for a in view.legal_actions
    )


def find_opportunity(
    view: Observation, incumbent: str, parent: Action, alternative: Action
) -> Opportunity | None:
    """Recognize a public economic choice on which the two strategies disagree."""
    if parent == alternative or not pivot_decision(view):
        return None
    kinds = {parent.kind, alternative.kind}
    tags = []
    if point_opportunity(view) != NONE:
        tags.append("point_build")
    newly = _newly_affordable(view)
    if newly:
        tags.append("newly_affordable")
    if (
        kinds & _EXPANSION_ACTIONS
        and _missing(view.hand, PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]) <= 2
        and nominate_contested_site(view) is not None
    ):
        tags.append("contested_expansion")
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = tuple(p for p in view.players if p.player_id != view.player_id)
    if kinds & _ARMY_ACTIONS:
        target = max(3, *(r.played_knights + 1 for r in rivals))
        if own.has_largest_army:
            pressure = any(
                r.played_knights + r.development_count >= own.played_knights for r in rivals
            )
        else:
            pressure = own.played_knights + view.development[0] >= target - 1
        if pressure:
            tags.append("army_pressure")
    if not tags or has_winning_route(view):
        return None
    army, _, _, production, _, contested, _ = midgame_features(view)
    direction = 1.0 if incumbent == "raw" else -1.0
    return Opportunity(
        parent,
        alternative,
        tuple(tags),
        (
            direction,
            float((alternative.kind in _POINT_BUILDS) - (parent.kind in _POINT_BUILDS)),
            float(newly),
            -direction * contested,
            direction * army,
            direction * production,
            max(r.victory_points for r in rivals) / view.rules.victory_points,
        ),
    )


@dataclass(frozen=True)
class ShortPivotModel:
    """Expected gain of a two-turn intervention and board-level fit uncertainty."""

    coefficients: tuple[float, ...]
    covariance: tuple[tuple[float, ...], ...]

    def __post_init__(self):
        size = len(FEATURE_NAMES) + 1
        if (
            len(self.coefficients) != size
            or len(self.covariance) != size
            or any(len(row) != size for row in self.covariance)
            or not all(isfinite(x) for x in self.coefficients)
            or not all(isfinite(x) for row in self.covariance for x in row)
        ):
            raise ValueError("short pivot model requires aligned finite coefficients")
        if any(
            self.covariance[i][i] < 0
            or any(abs(self.covariance[i][j] - self.covariance[j][i]) > 1e-10 for j in range(i))
            for i in range(size)
        ):
            raise ValueError(
                "short pivot model requires symmetric covariance and nonnegative variance"
            )

    def predict(self, features: tuple[float, ...]) -> tuple[float, float]:
        vector = (1.0, *features)
        mean = sum(w * x for w, x in zip(self.coefficients, vector, strict=True))
        variance = sum(
            x * sum(w * y for w, y in zip(row, vector, strict=True))
            for row, x in zip(self.covariance, vector, strict=True)
        )
        return mean, sqrt(max(0.0, variance))

    def as_dict(self) -> dict:
        return {
            "format": _FORMAT,
            "features": FEATURE_NAMES,
            "coefficients": self.coefficients,
            "covariance": self.covariance,
            "duration_own_turns": DURATION_OWN_TURNS,
            "cooldown_own_turns": COOLDOWN_OWN_TURNS,
            "deadband": DEADBAND,
        }

    @classmethod
    def load(cls, path: Path | str) -> ShortPivotModel:
        saved = json.loads(Path(path).read_bytes())
        model = cls(tuple(saved["coefficients"]), tuple(map(tuple, saved["covariance"])))
        canonical = json.loads(json.dumps(model.as_dict()))
        if any(saved.get(key) != value for key, value in canonical.items()):
            raise ValueError("short pivot model schema or safeguards changed")
        return model


class ShortPivotPolicy:
    """Gate a temporary strategy change and restore the incumbent before its third turn."""

    def __init__(self, incumbent: str, model: ShortPivotModel | None):
        self.incumbent = incumbent
        self.alternative = other_strategy(incumbent)
        self.parent = GuardedStrategy(incumbent)
        self.pivot = GuardedStrategy(self.alternative)
        self.model = model
        self._last_checked = -1
        self._restore_at: int | None = None
        self._reenter_at = 0
        self._triggers: list[dict] = []
        self._restores: list[dict] = []
        self._scored = 0

    def _enter(self, view: Observation, opportunity: Opportunity, mean, stderr):
        turn = view.context.turn_number
        self._restore_at = turn + DURATION_OWN_TURNS * len(view.players)
        self._reenter_at = self._restore_at + COOLDOWN_OWN_TURNS * len(view.players)
        self._triggers.append(
            {
                "turn": turn,
                "version": view.context.version,
                "restore_turn": self._restore_at,
                "incumbent": self.incumbent,
                "alternative": self.alternative,
                "tags": opportunity.tags,
                "features": dict(zip(FEATURE_NAMES, opportunity.features, strict=True)),
                "mean": mean,
                "stderr": stderr,
                "incumbent_action": asdict(opportunity.parent),
                "action": asdict(opportunity.alternative),
            }
        )

    def act(self, view: Observation) -> Action:
        turn = view.context.turn_number
        if self._restore_at is not None:
            if turn < self._restore_at:
                return self.pivot.act(view)
            action = self.parent.act(view)
            self._restores.append(
                {
                    "turn": turn,
                    "version": view.context.version,
                    "scheduled_turn": self._restore_at,
                    "incumbent": self.incumbent,
                    "action": asdict(action),
                }
            )
            self._restore_at = None
            return action

        action = self.parent.act(view)
        if (
            self.model is None
            or turn < self._reenter_at
            or turn <= self._last_checked
            or not pivot_decision(view)
        ):
            return action
        self._last_checked = turn
        opportunity = find_opportunity(view, self.incumbent, action, self.pivot.act(view))
        if opportunity is None:
            return action
        mean, stderr = self.model.predict(opportunity.features)
        self._scored += 1
        if mean <= max(DEADBAND, stderr):
            return action
        self._enter(view, opportunity, mean, stderr)
        return opportunity.alternative

    def audit(self) -> dict:
        return {
            "incumbent": self.incumbent,
            "active_goal": self.alternative if self._restore_at is not None else self.incumbent,
            "trigger_count": len(self._triggers),
            "restored_count": len(self._restores),
            "scored": self._scored,
            "triggers": tuple(self._triggers),
            "restores": tuple(self._restores),
        }
