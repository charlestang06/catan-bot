"""Second-settlement choices that price early purchases and potential trading partners."""

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import ZERO
from .opening_position_value import setup_stage
from .road_plan_value import ROLLS, board_production, maritime_ratios
from .v9_draft import _neural

_COSTS = np.array([
    np.add(PUBLIC_BUILD_COSTS["BUILD_ROAD"], PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]),
    PUBLIC_BUILD_COSTS["BUILD_CITY"],
    PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"],
])


def _income(by_roll):
    cumulative = np.cumsum(by_roll[ROLLS[:, :16]], axis=1)
    return cumulative[:, [7, 15], :]


def _trade_chances(view, layout):
    """Chance that at least one rival benefits under three equally likely purchase goals."""
    # Indices are sampled dice, horizon, resource we give, resource we ask for.
    no_partner = np.ones((len(ROLLS), 2, 5, 5))
    known = {belief.player_id: belief.lower for belief in view.beliefs}
    for rival in view.players:
        if rival.player_id == view.player_id:
            continue
        sites = [b for b in view.buildings if b.owner == rival.player_id]
        if not sites:
            continue
        by_roll = sum(layout.by_site_and_roll[b.vertex] * b.level for b in sites)
        hand = _income(by_roll) + known.get(rival.player_id, ZERO)
        balance = hand[:, :, None, :] - _COSTS
        # A rival accepts if our card advances its recipe and it can spare the requested one.
        mutually_useful = (balance[..., :, None] < 0) & (balance[..., None, :] > 0)
        no_partner *= 1.0 - mutually_useful.mean(axis=2)
    return 1.0 - no_partner


def _purchase_access(hand, ratios, trade_chances=None):
    balance = hand[:, :, None, :] - _COSTS
    surplus = np.maximum(0, balance)
    missing = np.maximum(0, -balance).sum(axis=-1)
    deficit = missing - (surplus // ratios).sum(axis=-1)
    access = (deficit <= 0).astype(float)
    if trade_chances is not None:
        # Selling one surplus card must leave all the maritime exchanges used above funded.
        sell = (surplus % ratios) > 0
        buy = balance < 0
        useful = sell[..., :, None] & buy[..., None, :]
        best_swap = (useful * trade_chances[:, :, None]).max(axis=(-1, -2))
        access += (deficit == 1) * best_swap
    return float(access.mean())


def choose_opening_action(view, incumbent_action, mode="market"):
    """Rerank the released neural opener's top three sites on the second placement only."""
    if mode not in ("market", "economy"):
        raise ValueError(f"unknown second-settlement mode: {mode}")
    if setup_stage(view) != 2 or len(view.legal_actions) < 2:
        return incumbent_action

    import torch

    with torch.inference_mode():
        logits = _neural()(view).logits.numpy()
    shortlist = np.argsort(-logits, kind="stable")[:3]
    layout = board_production(view.board)
    home = next(b.vertex for b in view.buildings if b.owner == view.player_id)
    trades = _trade_chances(view, layout) if mode == "market" else None
    best_score = -np.inf
    choice = incumbent_action
    for index in shortlist:
        action = view.legal_actions[index]
        site_income = layout.by_site_and_roll[action.target]
        grant = site_income.sum(axis=0)
        hand = _income(layout.by_site_and_roll[home] + site_income) + view.hand + grant
        ratios = maritime_ratios(layout.ports, (home, action.target))
        access = _purchase_access(hand, ratios, trades)
        # A 10-logit gap in the frozen opener costs ten points of purchase probability.
        score = access + 0.01 * float(logits[index] - logits[shortlist[0]])
        if score > best_score:
            choice, best_score = action, score
    return choice
