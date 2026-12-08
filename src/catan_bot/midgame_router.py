"""Abstaining midgame policy selection from the acting player's observation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from math import isfinite, sqrt
from pathlib import Path

from .board import RulesConfig
from .consequences import PUBLIC_BUILD_COSTS
from .contracts import Action, Observation
from .immediate_turn_win import immediate_win_action
from .joint_strategy import STRATEGIES, GuardedStrategy
from .race_ssl import _site_distances, post_roll_decision
from .settlement_sites import settlement_exclusion
from .strategy_controller import _missing, _production, _vertex_pips
from .turn_win_search import search_turn_win

FEATURE_NAMES = (
    "army_leverage",
    "city_readiness",
    "development_readiness",
    "production_edge",
    "expansion_access",
    "contested_access",
    "race_pressure",
)
MIN_TURN = 16
_STANDARD = RulesConfig.standard()
_DEV = "BUY_DEVELOPMENT_CARD"
_FORMAT = "colonist-rl.midgame-router/1"


def pivot_decision(view: Observation) -> bool:
    """The first own actionable post-roll decision is eligible from turn 16."""
    return (
        view.rules == _STANDARD
        and view.context.turn_number >= MIN_TURN
        and len(view.legal_actions) > 1
        and post_roll_decision(view)
    )


def has_winning_route(view: Observation) -> bool:
    """Keep the active strategy when a public win is already provable."""
    return immediate_win_action(view) is not None or (
        view.own_victory_points >= view.rules.victory_points - 3
        and search_turn_win(view).proof is not None
    )


def _army_leverage(view, own, rivals) -> float:
    hand_knights = view.development[0]
    # Rival cards have unknown types. Discount public counts as a pressure proxy.
    rival_pressure = max(p.played_knights + 0.5 * p.development_count for p in rivals)
    if own.has_largest_army:
        return max(-1.0, min(1.0, (rival_pressure - own.played_knights - hand_knights + 1) / 3))
    target = max(3, *(p.played_knights + 1 for p in rivals))
    margin = own.played_knights + hand_knights - target
    return max(-1.0, min(1.0, (2 + margin) / 3))


def midgame_features(view: Observation) -> tuple[float, ...]:
    """Use own cards, public player counts, current production and feasible geometry."""
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = tuple(p for p in view.players if p.player_id != view.player_id)
    pips = _vertex_pips(view, suppress_robber=True)
    wood, brick, sheep, wheat, ore = _production(view, pips)
    production_edge = max(min(sheep, wheat, ore), min(1.5 * wheat, ore)) - min(wood, brick)
    has_upgrade = own.cities_left and any(
        b.owner == view.player_id and b.level == 1 for b in view.buildings
    )
    city_readiness = (
        1 - _missing(view.hand, PUBLIC_BUILD_COSTS["BUILD_CITY"]) / 5 if has_upgrade else -1.0
    )
    can_draw = sum(e.kind == _DEV for e in view.events) < sum(view.rules.development_cards)
    development_readiness = (
        1 - _missing(view.hand, PUBLIC_BUILD_COSTS[_DEV]) / 3 if can_draw else -1
    )

    excluded = settlement_exclusion(view.board, view.buildings)
    sites = _site_distances(view, view.player_id, excluded)
    rival_frontiers = [_site_distances(view, p.player_id, excluded) for p in rivals]
    quality = {site: sum(pips[site]) * (1 - 0.35 * distance) for site, distance in sites.items()}
    contested = [
        score
        for site, score in quality.items()
        if any(frontier.get(site, 2) <= sites[site] for frontier in rival_frontiers)
    ]
    lead_score = max(view.own_victory_points, *(p.victory_points for p in rivals))
    return (
        _army_leverage(view, own, rivals),
        city_readiness,
        development_readiness,
        max(-1.0, min(1.0, production_edge / 12)),
        min(1.0, max(quality.values(), default=0.0) / 14),
        min(1.0, max(contested, default=0.0) / 14),
        min(1.0, lead_score / view.rules.victory_points),
    )


@dataclass(frozen=True)
class MidgameModel:
    """A paired win-rate difference and its delete-board jackknife uncertainty."""

    coefficients: tuple[float, ...]
    covariance: tuple[tuple[float, ...], ...]
    deadband: float = field(default=0.08, init=False)
    cooldown_own_turns: int = field(default=3, init=False)
    reversal_drift: float = field(default=0.20, init=False)

    def __post_init__(self):
        n = len(FEATURE_NAMES) + 1
        if (
            len(self.coefficients) != n
            or len(self.covariance) != n
            or any(len(row) != n for row in self.covariance)
            or not all(isfinite(w) for w in self.coefficients)
            or not all(isfinite(w) for row in self.covariance for w in row)
        ):
            raise ValueError("midgame model requires aligned finite coefficients and covariance")
        if any(
            self.covariance[i][i] < 0
            or any(abs(self.covariance[i][j] - self.covariance[j][i]) > 1e-10 for j in range(i))
            for i in range(n)
        ):
            raise ValueError("midgame model requires symmetric covariance with positive variance")

    def predict(self, features: tuple[float, ...]) -> tuple[float, float]:
        """Return Knight/city minus raw win probability and one standard error."""
        vector = (1.0, *features)
        mean = sum(w * x for w, x in zip(self.coefficients, vector, strict=True))
        variance = sum(
            x * sum(a * y for a, y in zip(row, vector, strict=True))
            for x, row in zip(vector, self.covariance, strict=True)
        )
        return mean, sqrt(max(0.0, variance))

    def recommend(self, mean: float, stderr: float, active: str) -> tuple[str, str]:
        """Make a single-shot recommendation before applying across-turn hysteresis."""
        target = "knight_city" if mean > 0 else "raw"
        if abs(mean) <= self.deadband:
            return active, "deadband"
        if abs(mean) <= stderr:
            return active, "uncertain"
        if target == active:
            return active, "already_preferred"
        return target, "switch"

    def as_dict(self) -> dict:
        return {
            "format": _FORMAT,
            "features": FEATURE_NAMES,
            "coefficients": self.coefficients,
            "covariance": self.covariance,
            "deadband": self.deadband,
            "cooldown_own_turns": self.cooldown_own_turns,
            "reversal_drift": self.reversal_drift,
            "min_turn": MIN_TURN,
        }

    @classmethod
    def load(cls, path: Path | str) -> MidgameModel:
        saved = json.loads(Path(path).read_text())
        model = cls(tuple(saved["coefficients"]), tuple(map(tuple, saved["covariance"])))
        expected = json.loads(json.dumps(model.as_dict()))
        if any(saved.get(name) != value for name, value in expected.items()):
            raise ValueError("midgame model schema or switch safeguards changed")
        return model


class MidgameRouter:
    """Choose a guarded fixed strategy from public evidence once per eligible turn."""

    def __init__(self, initial_goal: str, model: MidgameModel):
        if initial_goal not in STRATEGIES:
            raise ValueError(f"unknown initial midgame strategy {initial_goal}")
        self.initial_goal = self.active_goal = initial_goal
        self.model = model
        self._actors = {goal: GuardedStrategy(goal) for goal in STRATEGIES}
        self._last_checked_turn = -1
        self._last_switch: tuple[int, float] | None = None
        self._checks: list[dict] = []

    def _check(self, view: Observation) -> None:
        turn = view.context.turn_number
        self._last_checked_turn = turn
        prior = self.active_goal
        row = {"turn": turn, "prior_goal": prior, "active_goal": prior, "reason": "winning_route"}
        if not has_winning_route(view):
            features = midgame_features(view)
            mean, stderr = self.model.predict(features)
            target, reason = self.model.recommend(mean, stderr, prior)
            if target != prior and self._last_switch is not None:
                old_turn, old_mean = self._last_switch
                if turn - old_turn < len(view.players) * self.model.cooldown_own_turns:
                    target, reason = prior, "cooldown"
                elif abs(mean - old_mean) < self.model.reversal_drift:
                    target, reason = prior, "reversal_drift"
            if target != prior:
                self.active_goal = target
                self._last_switch = (turn, mean)
            row.update(
                features=dict(zip(FEATURE_NAMES, features, strict=True)),
                mean=mean,
                stderr=stderr,
                active_goal=self.active_goal,
                reason=reason,
            )
        self._checks.append(row)

    def act(self, view: Observation) -> Action:
        if view.context.turn_number > self._last_checked_turn and pivot_decision(view):
            self._check(view)
        return self._actors[self.active_goal].act(view)

    def audit(self) -> dict:
        return {
            "initial_goal": self.initial_goal,
            "active_goal": self.active_goal,
            "switch_count": sum(row["reason"] == "switch" for row in self._checks),
            "checks": tuple(
                row | {"features": row["features"].copy()} if "features" in row else row.copy()
                for row in self._checks
            ),
        }
