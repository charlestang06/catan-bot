"""Choose both opening settlements from a four-seat draft and empirical terminal outcomes."""

from functools import lru_cache

import numpy as np

from .opening_position_value import _ROLLS, setup_stage
from .road_plan_value import board_production
from .v9_draft import _geometry, _portfolio, draft_choice

FEATURES = (
    "gross_pips",
    "scarcity_weighted_pips",
    "ore_pips",
    "city_rate",
    "dev_rate",
    "settlement_rate",
    "port_production",
    "number_coverage",
    "wood_initial_cards",
    "roll_8_affordable_build_city",
    "roll_16_affordable_build_settlement",
)
# Refit from the archived board-level development split with the published fit script.
_COEFFICIENT = np.array(
    [
        0.018914261,
        -0.001783616,
        -0.016299225,
        0.081802538,
        0.016441452,
        0.021857718,
        -0.016882827,
        -0.048382419,
        -0.016655712,
        0.361717031,
        -0.0209447,
    ]
)


@lru_cache(maxsize=16)
def _eight_and_sixteen_roll_income(board):
    # The same public dice scenarios were used in the archived opening feature records.
    production = board_production(board).by_site_and_roll
    return tuple(production[:, _ROLLS[:, :h], :].sum(axis=2) for h in (8, 16))


def pair_features(board, first, second):
    first, second = np.broadcast_arrays(first, second)
    pips, numbers, grants, ratios, *_ = _geometry(board)
    total = pips[first] + pips[second]
    grant = grants[second]
    ratio = np.minimum(ratios[first], ratios[second])
    supply = pips.sum(axis=0) / 6
    scarcity = supply.mean() / np.maximum(1, supply)
    eight, sixteen = _eight_and_sixteen_roll_income(board)
    city = eight[first] + eight[second] + grant[..., None, :]
    settlement = sixteen[first] + sixteen[second] + grant[..., None, :]
    return np.stack(
        (
            total.sum(axis=-1),
            total @ scarcity,
            total[..., 4],
            np.minimum(total[..., 3] / 2, total[..., 4] / 3),
            total[..., 2:].min(axis=-1),
            total[..., :4].min(axis=-1),
            (total * (1 / ratio - 1 / 4)).sum(axis=-1),
            ((numbers[first] + numbers[second]) > 0).sum(axis=-1),
            grant[..., 0],
            ((city[..., 3] >= 2) & (city[..., 4] >= 3)).mean(axis=-1),
            (settlement[..., :4] >= 1).all(axis=-1).mean(axis=-1),
        ),
        axis=-1,
    )


@lru_cache(maxsize=16)
def _score_pairs(board):
    sites = np.arange(len(board.vertices))
    return pair_features(board, sites[:, None], sites[None, :]) @ _COEFFICIENT


def _empirical_portfolio(view, allowed):
    _, single, rivals, blocked, profiles, shocks = _portfolio(view, allowed)
    return _score_pairs(view.board), single, rivals, blocked, profiles, shocks


def choose_expert_open(view, incumbent):
    """Select a legal pair conditional on the return-pick options in 20 modeled snake drafts."""
    if setup_stage(view) is None or len(view.legal_actions) < 2:
        return incumbent
    return draft_choice(view, incumbent, portfolio=_empirical_portfolio)
