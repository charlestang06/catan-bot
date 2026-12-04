"""Human action-kind probabilities for ordinary classic four-player turns."""

import json
from functools import lru_cache
from importlib.resources import files

import numpy as np

from ..board import RulesConfig
from ..contracts import Observation, PublicPlayer
from .public_turn_planner import _context_supported

KINDS = (
    "END_TURN",
    "BUILD_ROAD",
    "BUILD_SETTLEMENT",
    "BUILD_CITY",
    "BUY_DEVELOPMENT_CARD",
    "MARITIME_TRADE",
    "PLAY_KNIGHT_CARD",
    "PLAY_MONOPOLY",
    "PLAY_ROAD_BUILDING",
    "PLAY_YEAR_OF_PLENTY",
)
PURCHASES = KINDS[1:5]


def purchase_features(own: PublicPlayer, players) -> tuple[float, ...]:
    """Public features available from both tournament events and a seated player's view."""
    rivals = [p for p in players if p.player_id != own.player_id]
    return (
        1.0,
        own.victory_points / 10,
        max(p.victory_points for p in rivals) / 10,
        (15 - own.roads_left) / 8,
        (5 - own.settlements_left) / 3,
        (4 - own.cities_left) / 2,
        own.development_count / 3,
        own.played_knights / 3,
        float(own.has_longest_road),
        float(own.has_largest_army),
        max(p.played_knights for p in rivals) / 3,
        max(p.development_count for p in rivals) / 3,
        max(15 - p.roads_left for p in rivals) / 8,
    )


def menu_inputs(view: Observation):
    own = next(p for p in view.players if p.player_id == view.player_id)
    public = purchase_features(own, view.players)
    available = {a.kind for a in view.legal_actions}
    mask = np.array([k in available for k in KINDS], dtype=bool)
    features = np.array(
        [
            1.0,
            *(n / 4 for n in view.hand),
            public[1],
            public[2],
            own.roads_left / 15,
            own.settlements_left / 5,
            own.cities_left / 4,
            own.development_count / 5,
            *mask[1:],
        ]
    )
    return np.asarray(public), features, mask


@lru_cache(maxsize=1)
def _coefficients():
    model = json.loads(files(__package__).joinpath("human_spending.json").read_text())
    if model["kinds"] != list(KINDS) or model["purchases"] != list(PURCHASES):
        raise ValueError("tournament spending model has incompatible action kinds")
    return tuple(np.asarray(model[key]) for key in ("division1", "purchase_log_prior", "stac"))


def purchase_offset(public, coefficients, log_prior):
    # Center the log odds relative to the tournament's overall purchase frequencies.
    # The private-hand model supplies the level of spending versus saving or trading.
    odds = public @ coefficients - log_prior
    return odds - odds.mean(axis=-1, keepdims=True)


def supports_spending(view: Observation) -> bool:
    if (
        view.rules != RulesConfig.standard()
        or not _context_supported(view)
        or {p.player_id for p in view.players} != set(range(4))
    ):
        return False
    available = {a.kind for a in view.legal_actions}
    return "END_TURN" in available and available.issubset(KINDS)


def spending_kind(view: Observation) -> str | None:
    if not supports_spending(view) or all(a.kind == "END_TURN" for a in view.legal_actions):
        return None
    public, features, mask = menu_inputs(view)
    championship, log_prior, private = _coefficients()
    scores = features @ private
    scores[1:5] += purchase_offset(public, championship, log_prior)
    return KINDS[int(np.where(mask, scores, -np.inf).argmax())]
