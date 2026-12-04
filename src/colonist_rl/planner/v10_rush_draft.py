"""Forecast first-city and development-card tempo, then rank opening pairs from human wins."""

from functools import lru_cache

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from .opening_position_value import setup_stage
from .road_plan_value import ROLLS, board_production
from .v9_draft import _geometry, _portfolio, draft_choice

FEATURES = (
    "gross_pips",
    "scarce_wheat_ore",
    "city_uptime",
    "city_then_cards",
    "direct_cards",
    "settlement_bottleneck",
    "harbor_income",
    "road_grant",
    "robber_exposure",
)
# Conditional winner fit on the archived 70-game D1 development split.
_COEFFICIENTS = np.array(
    [
        0.075213137,
        0.267955174,
        0.632535747,
        0.196171739,
        0.171413841,
        0.126108795,
        0.042754733,
        0.254127543,
        0.199899517,
    ]
)
_CITY = np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"])
_DEV = np.array(PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
# Twenty-four shared dice sequences, eight own turns, and no future match randomness.
_DICE = ROLLS[:24, :32].reshape(24, 8, 4)


def _can_pay(hands, cost, ratios):
    diff = hands - cost
    return (np.maximum(0, diff) // ratios).sum(-1) >= np.maximum(0, -diff).sum(-1)


def _pay_city(hands, ratios):
    """Preserve the city recipe, then export whole stacks, best harbor first."""
    balance = np.maximum(hands - _CITY, 0)
    need = np.maximum(_CITY - hands, 0).sum(-1)
    # Each pair has its own harbors. On a tie spend wood/brick before future dev materials.
    order = np.argsort(ratios[:, 0], axis=-1, kind="stable")
    for resource in order.T:
        idx = resource[:, None, None]
        available = np.take_along_axis(balance, idx, axis=-1)[..., 0]
        rate = np.take_along_axis(ratios, idx, axis=-1)[..., 0]
        exchanged = np.minimum(available // rate, need)
        np.put_along_axis(balance, idx, (available - exchanged * rate)[..., None], axis=-1)
        need -= exchanged
    return need == 0, balance


@lru_cache(maxsize=24)
def _site_income(board):
    production = board_production(board).by_site_and_roll
    # Number faces shared by a pair covary in each path. One settlement per site is modeled.
    by_turn = production[:, _DICE].sum(axis=3, dtype=np.int16)
    exposure = np.zeros((len(board.vertices), len(board.tiles)), dtype=np.int16)
    for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
        if tile.number:
            exposure[list(vertices), tile.id] = 6 - abs(7 - tile.number)
    return by_turn, exposure


def pair_features(board, first, second):
    """One row per ordered, completed pair. Features use only public board geometry."""
    first, second = np.broadcast_arrays(first, second)
    shape = first.shape
    a, b = first.reshape(-1), second.reshape(-1)
    pips, _, grants, rates, *_ = _geometry(board)
    by_turn, exposure = _site_income(board)
    total = pips[a] + pips[b]
    # Use the scarce OWS anchor as the first city, with total income as its tie breaker.
    anchor_value = pips @ [0.65, 0.65, 0.85, 1.25, 1.35]
    anchor = np.where(anchor_value[a] >= anchor_value[b], a, b)
    ratios = np.minimum(rates[a], rates[b]).astype(np.int16)[:, None, :]
    grant = grants[b].astype(np.int16)
    shape_hand = (len(a), len(_DICE), 5)
    city_hand = np.broadcast_to(grant[:, None, :], shape_hand).copy()
    direct_hand = city_hand.copy()
    has_city = np.zeros(shape_hand[:-1], dtype=bool)
    tempo = np.zeros((len(a), 3))
    for turn in range(8):
        rolled = by_turn[a, :, turn] + by_turn[b, :, turn]
        direct_hand += rolled
        city_hand += rolled + has_city[..., None] * by_turn[anchor, :, turn]
        can_city, paid = _pay_city(city_hand, ratios)
        now = can_city & ~has_city
        city_hand = np.where(now[..., None], paid, city_hand)
        has_city |= now
        tempo[:, 0] += has_city.mean(1)
        # At each milestone, how many total devs could that route have paid for?
        # Bank trades are aggregated only over the held, unspent post-city resources.
        if turn in (3, 7):
            for k in range(1, 5):
                tempo[:, 1] += (has_city & _can_pay(city_hand, k * _DEV, ratios)).mean(1)
                tempo[:, 2] += _can_pay(direct_hand, k * _DEV, ratios).mean(1)
    scarcity = np.maximum(1, pips.sum(0) / 6)
    designs = np.column_stack(
        (
            total.sum(1),
            (total[:, 3:] / scarcity[3:]).sum(1),
            tempo[:, 0] / 8,
            tempo[:, 1] / 2,
            tempo[:, 2] / 2,
            total[:, :4].min(1),
            (total * (1 / ratios[:, 0] - 0.25)).sum(1),
            (grant[:, 0] > 0) & (grant[:, 1] > 0),
            (exposure[a] + exposure[b]).max(1) / np.maximum(1, total.sum(1)),
        )
    )
    return designs.reshape((*shape, len(FEATURES)))


@lru_cache(maxsize=24)
def _scores(board):
    n = len(board.vertices)
    scores = np.zeros((n, n))
    # Batching keeps the dice-path arrays small even across a full board of pairs.
    for start in range(0, n, 6):
        first = np.arange(start, min(n, start + 6))[:, None]
        rows = pair_features(board, first, np.arange(n)[None, :])
        scores[start : start + len(first)] = rows @ _COEFFICIENTS
    return scores


def _rush_portfolio(view, allowed):
    _, single, pairs, blocked, roles, shocks = _portfolio(view, allowed)
    return _scores(view.board), single, pairs, blocked, roles, shocks


def choose_rush_draft(view, incumbent):
    """Use all legal sites and rank our pair against the other three projected portfolios."""
    if setup_stage(view) is None or len(view.players) != 4 or len(view.legal_actions) < 2:
        return incumbent
    return draft_choice(view, incumbent, portfolio=_rush_portfolio)
