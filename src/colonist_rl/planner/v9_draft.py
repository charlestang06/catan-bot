"""Four-player snake-draft search over competing production engines."""

from functools import lru_cache
from importlib.resources import as_file, files

import numpy as np

from ..contracts import RESOURCES
from .opening_position_value import setup_stage
from .policy import V9PlannerBase


@lru_cache(maxsize=48)
def _geometry(board):
    n = len(board.vertices)
    pips = np.zeros((n, 5))
    numbers = np.zeros((n, 13))
    grants = np.zeros((n, 5))
    ratios = np.full((n, 5), 4.0)
    for tile, corners in zip(board.tiles, board.tile_vertices, strict=True):
        if tile.number and tile.resource in RESOURCES:
            resource = RESOURCES.index(tile.resource)
            weight = 6 - abs(7 - tile.number)
            pips[list(corners), resource] += weight
            numbers[list(corners), tile.number] += weight
            grants[list(corners), resource] += 1
    for port in board.ports:
        if port.resource is None:
            ratios[list(port.vertices)] = np.minimum(ratios[list(port.vertices)], port.ratio)
        else:
            ratios[list(port.vertices), RESOURCES.index(port.resource)] = port.ratio
    graph = np.zeros((n, n), dtype=np.int8)
    for a, b in board.edges:
        graph[a, b] = graph[b, a] = 1
    blocked = (graph + np.eye(n)) > 0
    two_away = (graph @ graph > 0) & ~blocked
    # Shared profiles and preference shocks across every counterfactual choice.
    rng = np.random.default_rng(26733)
    profiles = rng.integers(0, 4, (20, 4))
    noise = rng.gumbel(size=(8, 20, n))
    return pips, numbers, grants, ratios, blocked, two_away, profiles, noise


def _funding_time(pips, grant, rates, cost):
    """Mean-income rolls required to fund the recipe while reserving its own cards."""
    low = np.zeros(pips.shape[:-1])
    high = np.full_like(low, 90.0)
    for _ in range(7):
        mid = (low + high) * 0.5
        balance = grant + pips * (mid[..., None] / 36) - cost
        # Fractional surplus is less useful than freely divisible maritime credits.
        credits = (np.maximum(balance - 0.55, 0) / rates).sum(axis=-1)
        ready = credits >= np.maximum(-balance, 0).sum(axis=-1)
        high = np.where(ready, mid, high)
        low = np.where(ready, low, mid)
    return high


def _portfolio(view, allowed):
    pips, numbers, grants, ratios, block, reach, profiles, shocks = _geometry(view.board)
    n = len(pips)
    weights = np.array([0.91, 0.91, 0.94, 1.22, 1.36])
    site = pips @ weights
    total = pips[:, None] + pips[None, :]
    rates = np.minimum(ratios[:, None], ratios[None, :])
    grant = grants[None, :] + np.asarray(view.hand)
    city = _funding_time(total, grant, rates, [0, 0, 0, 2, 3])
    expansion = _funding_time(total, grant, rates, [2, 2, 1, 1, 0])
    dev = _funding_time(total, grant, rates, [0, 0, 1, 1, 1])
    target = (
        (reach[:, None] | reach[None, :])
        & ~block[:, None]
        & ~block[None, :]
        & allowed[None, None, :]
    )
    # A third site is worth its production and the scarce cards it introduces.
    extension = site[None, None, :] + np.einsum("ijr,kr->ijk", 1.2 / (2 + total), pips)
    best_extension = np.where(target, extension, 0).max(axis=-1)
    gross = total @ weights
    diversity = np.sum(1 - np.exp(-total / 2.5), axis=-1)
    stack = np.max(numbers[:, None] + numbers[None, :], axis=-1)
    upgrade = np.maximum(site[:, None], site[None, :])
    # Production gained by the earliest valuable investment, discounted over 48 table rolls.
    growth = np.maximum(
        upgrade * np.maximum(0, 1 - city / 48),
        0.81 * best_extension * np.maximum(0, 1 - expansion / 48),
    )
    port_income = np.sum(np.maximum(total - 3.5, 0) * (4 / rates - 1), axis=-1)
    equity = (
        gross
        + 1.5 * diversity
        + 0.66 * growth
        + 0.48 * port_income
        + 1.7 * np.maximum(0, 1 - dev / 23)
        - 0.18 * stack
    )
    # Other drafters value raw production, complementary pairs, cities or expansion.
    preferences = np.array(
        [
            [1.0, 1.0, 1.0, 1.0, 1.0],
            [1.0, 1.0, 0.93, 1.13, 1.18],
            [0.67, 0.67, 1.02, 1.37, 1.47],
            [1.27, 1.27, 0.97, 1.02, 0.85],
        ]
    )
    single = preferences @ pips.T + 0.7 * (pips > 0).sum(axis=-1)
    pair = np.stack(
        [
            total @ profile + 1.35 * diversity + 0.25 * growth + 0.27 * port_income
            for profile in preferences
        ]
    )
    assert equity.shape == (n, n)
    return equity, single, pair, block, profiles, shocks


def draft_choice(view, incumbent, portfolio=_portfolio):
    if setup_stage(view) is None or len(view.legal_actions) <= 1:
        return incumbent
    position = len(view.buildings)
    if position >= 8:
        return incumbent
    snake = (0, 1, 2, 3, 3, 2, 1, 0)
    actor = view.player_id
    order = tuple((actor - snake[position] + s) % 4 for s in snake)
    sites = np.array([a.target for a in view.legal_actions])
    n = len(view.board.vertices)
    allowed = np.zeros(n, dtype=bool)
    allowed[sites] = True
    equity, single, pair, block, profiles, shocks = portfolio(view, allowed)
    worlds = len(profiles)
    choices = np.repeat(sites, worlds)
    sampled = np.tile(np.arange(worlds), len(sites))
    rows = np.arange(len(choices))
    vacant = np.broadcast_to(allowed, (len(rows), n)).copy()
    first = np.full((len(rows), 4), -1, dtype=int)
    second = first.copy()
    for b in view.buildings:
        dest = first if first[0, b.owner] < 0 else second
        dest[:, b.owner] = b.vertex
    for turn in range(position, 8):
        seat = order[turn]
        if turn == position:
            selected = choices
        else:
            if turn < 4:
                score = single[profiles[sampled, seat]]
            elif seat == actor:
                score = equity[first[:, seat]]
            else:
                score = pair[profiles[sampled, seat], first[:, seat]]
            random_utility = (
                0 if seat == actor else (1.35 if turn < 4 else 1.0) * shocks[turn, sampled]
            )
            selected = np.where(vacant, score + random_utility, -np.inf).argmax(axis=1)
        if not np.all(vacant[rows, selected]):
            return incumbent
        (first if turn < 4 else second)[:, seat] = selected
        vacant &= ~block[selected]
    values = equity[first, second]
    opponents = np.delete(values, actor, axis=1)
    advantage = values[:, actor] - 0.21 * opponents.max(axis=1) - 0.08 * opponents.mean(axis=1)
    scores = advantage.reshape(len(sites), worlds)
    robust = 0.8 * scores.mean(axis=1) + 0.2 * np.quantile(scores, 0.25, axis=1)
    # Deterministic preference for the incumbent when the expected values coincide.
    robust += np.array([1e-8 if a == incumbent else 0 for a in view.legal_actions])
    return view.legal_actions[int(robust.argmax())]


class DraftPolicy(V9PlannerBase):
    def __init__(self):
        super().__init__()
        self.identity += "+joint-draft"

    @staticmethod
    def opening_choice(view, incumbent):
        return draft_choice(view, incumbent)

    def act(self, view):
        incumbent = super().act(view)
        if view.context.kind == "BUILD_INITIAL_SETTLEMENT":
            return self.opening_choice(view, incumbent)
        return incumbent


@lru_cache(maxsize=1)
def _neural():
    from ..settlement_graph import load_opening_policy

    with as_file(files(__package__).joinpath("v9_opening_weights.pt")) as path:
        return load_opening_policy(
            path,
            expected_weights_sha256="a49cf061b72bfb8b6c38addda1876603c018d1275722a4557cb6d46e3d9c319a",
        )


def neural_opening_choice(view, incumbent):
    """Choose a setup settlement with the frozen opening network."""
    if setup_stage(view) is None:
        return incumbent
    import torch

    with torch.inference_mode():
        return view.legal_actions[int(_neural()(view).logits.argmax())]


class NeuralDraftPolicy(DraftPolicy):
    def __init__(self):
        super().__init__()
        self.identity = "v8+ssl-180-settlements"

    opening_choice = staticmethod(neural_opening_choice)
