"""Compare snake-draft portfolios by the point-producing economy they can build."""

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from .opening_position_value import opening_slate, setup_stage
from .v9_draft import _geometry, _portfolio, draft_choice

_CITY = np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"])
_EXPAND = np.add(PUBLIC_BUILD_COSTS["BUILD_ROAD"], PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"])
_CARD = np.array(PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
_HORIZON = 52.0  # table rolls, about thirteen own turns
_WEIGHTS = np.array([0.90, 0.90, 1.0, 1.20, 1.35])


def _affordable(hand, cost, ratios):
    balance = np.floor(hand + 1e-8) - cost
    missing = np.maximum(-balance, 0).sum(axis=-1)
    credits = (np.maximum(balance, 0) // ratios).sum(axis=-1)
    return credits >= missing


def _invest(hand, pips, ratios, cost, remaining, eligible, addition):
    """Wait for whole cards, pay the real maritime ratios and then start the new income."""
    can = eligible & _affordable(hand + pips * remaining[..., None] / 36, cost, ratios)
    lo, hi = np.zeros_like(remaining), remaining.copy()
    for _ in range(8):
        mid = (lo + hi) / 2
        ready = _affordable(hand + pips * mid[..., None] / 36, cost, ratios)
        hi = np.where(ready, mid, hi)
        lo = np.where(ready, lo, mid)
    delay = np.where(_affordable(hand, cost, ratios), 0, hi)
    # A failed investment leaves the entire remaining window for the other route's next move.
    delay = np.where(can, delay, 0)
    held = hand + pips * (delay[..., None] / 36)
    balance = held - cost
    missing = np.maximum(0, cost - np.floor(held + 1e-8))
    # Earmark fractional income in missing currencies. Only surplus whole cards can be exported.
    paid = balance + missing
    need = missing.sum(axis=-1).astype(int)
    order = np.argsort(ratios + _WEIGHTS * 0.01, axis=-1, kind="stable")
    for j in range(5):
        resource = order[..., j : j + 1]
        amount = np.take_along_axis(paid, resource, axis=-1)[..., 0]
        rate = np.take_along_axis(ratios, resource, axis=-1)[..., 0]
        exchanged = np.minimum(need, np.floor(np.maximum(0, amount) + 1e-8) // rate).astype(int)
        np.put_along_axis(paid, resource, (amount - exchanged * rate)[..., None], axis=-1)
        need -= exchanged
    return (
        np.where(can[..., None], paid, held),
        pips + np.where(can[..., None], addition, 0),
        remaining - delay,
        can,
    )


def _route(
    initial_hand, income, ratios, expansion, expansion_ratios, reachable, upgrade, *, city_first
):
    """Project an expansion or two-city economy before spending its remaining hand on cards."""
    shape = income.shape[:-1]
    remaining = np.full(shape, _HORIZON)
    open_to_all = np.ones(shape, dtype=bool)
    if city_first:
        stages = ((_CITY, upgrade, open_to_all), (_CITY, income - upgrade, open_to_all))
    else:
        stages = ((_EXPAND, expansion, reachable), (_CITY, upgrade, open_to_all))
    hand = initial_hand
    original = income
    points = np.zeros(shape)
    for stage, (cost, addition, eligible) in enumerate(stages):
        hand, income, remaining, bought = _invest(
            hand, income, ratios, cost, remaining, eligible, addition
        )
        # An earlier point and an earlier productive building have more time to matter.
        points += bought * (0.75 + 0.25 * remaining / _HORIZON)
        if stage == 0 and not city_first:
            ratios = np.where(bought[..., None], np.minimum(ratios, expansion_ratios), ratios)
    final_hand = hand + income * (remaining[..., None] / 36)
    cards = sum(_affordable(final_hand, k * _CARD, ratios).astype(float) for k in range(1, 7))
    # Bought developments can contain hidden points or supply the three Knights for Army.
    # Income values future purchases beyond the initial horizon, even after consuming the grant.
    return points + 0.46 * cards + (income @ _WEIGHTS) / 23 + (original @ _WEIGHTS) / 80


def _growth_portfolio(view, allowed):
    prior, single, pairs, blocked, profiles, noise = _portfolio(view, allowed)
    pips, _, grants, ports, _, reach, _, _ = _geometry(view.board)
    income = pips[:, None] + pips[None, :]
    ratios = np.minimum(ports[:, None], ports[None, :])
    scores = pips @ _WEIGHTS
    upgrade = np.where(
        (scores[:, None] >= scores[None, :])[..., None], pips[:, None], pips[None, :]
    )
    # The two setup roads can reach a site two edges from either home. Occupied sites and
    # neighbors of each proposed settlement are already excluded. Later rival blocks are uncertain.
    candidates = (reach[:, None] | reach[None, :]) & ~blocked[:, None] & ~blocked[None, :] & allowed
    complement = np.einsum("ijr,kr->ijk", 1.0 / (1 + income), pips)
    extension = np.argmax(np.where(candidates, scores + 1.4 * complement, -np.inf), axis=-1)
    args = (
        grants[None, :],
        income,
        ratios,
        pips[extension],
        ports[extension],
        candidates.any(axis=-1),
        upgrade,
    )
    growth = np.maximum(_route(*args, city_first=True), _route(*args, city_first=False))
    # The draft prior retains resource coverage and risk from concentration on the same roll.
    legal_pairs = ~blocked
    growth *= prior[legal_pairs].std() / max(growth[legal_pairs].std(), 1e-8)
    return 0.30 * prior + 0.70 * growth, single, pairs, blocked, profiles, noise


def choose_strength_open(view, incumbent, mode="growth"):
    """A pure opening replacement. The incumbent supplies the roads and subsequent game."""
    if setup_stage(view) is None or len(view.legal_actions) < 2:
        return incumbent
    if mode == "recipe":
        return max(opening_slate(view, incumbent), key=lambda option: option.recipe_score).action
    if mode != "growth":
        raise ValueError(f"unknown opening mode {mode!r}")
    return draft_choice(view, incumbent, portfolio=_growth_portfolio)
