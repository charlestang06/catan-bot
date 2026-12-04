"""Value a fundable third settlement on the neural opener's actual first road."""

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
import torch

from ..contracts import Action, Building, VisibleEvent
from .opening_position_value import _COSTS, setup_stage
from .road_plan_value import ROAD_COST, ROLLS, SETTLEMENT_COST, board_production
from .v9_discard_policy import DiscardValuePolicy
from .v9_draft import _geometry, _neural

_SNAKE = (0, 1, 2, 3, 3, 2, 1, 0)
_EXPANSION = ROAD_COST + SETTLEMENT_COST
_FOLLOWUPS = np.stack((_COSTS[3], _EXPANSION, _COSTS[2]))
# Raw epoch-180 logits are sharply overconfident on 210 first picks from the
# 70-board D1 development split. Their maximum-likelihood temperature was 10.026.
_DRAFT_TEMPERATURE = 10.0


def _first_road_menu(view, site):
    actor = view.player_id
    occupied = {r.edge for r in view.roads}
    edges = board_production(view.board).edges_by_neighbor[site]
    menu = tuple(
        sorted((Action("BUILD_ROAD", e) for e in edges.values() if e not in occupied), key=repr)
    )
    version = view.context.version + 1
    return replace(
        view,
        context=replace(view.context, kind="BUILD_INITIAL_ROAD", version=version),
        players=tuple(
            replace(p, settlements_left=p.settlements_left - 1, victory_points=p.victory_points + 1)
            if p.player_id == actor
            else p
            for p in view.players
        ),
        buildings=tuple(sorted((*view.buildings, Building(site, actor)), key=lambda b: b.vertex)),
        legal_actions=menu,
        events=(*view.events, VisibleEvent(version, "BUILD_SETTLEMENT", actor))[-64:],
    )


def _funded(hands, cost, ratios):
    balance = hands - cost
    return (np.maximum(balance, 0) // ratios).sum(axis=-1) >= np.maximum(-balance, 0).sum(axis=-1)


def _pay_expansion(hands, rates):
    """Reserve each recipe card, then pay for missing ones at the cheapest open ports."""
    rates = np.broadcast_to(rates, hands.shape)
    missing = np.maximum(_EXPANSION - hands, 0).sum(axis=-1)
    surplus = np.maximum(hands - _EXPANSION, 0)
    order = np.argsort(rates, axis=-1, kind="stable")
    for index in range(len(_EXPANSION)):
        resource = order[..., index : index + 1]
        amount = np.take_along_axis(surplus, resource, axis=-1)
        price = np.take_along_axis(rates, resource, axis=-1)
        trades = np.minimum(amount // price, missing[..., None])
        np.put_along_axis(surplus, resource, amount - trades * price, axis=-1)
        missing -= trades[..., 0]
    return missing == 0, surplus


def _new_port_opens_build(hands, old, new):
    """An actual recipe must become payable to earn the conditional harbor bonus."""
    before = _funded(hands[..., None, :], _FOLLOWUPS, old[..., None, :])
    after = _funded(hands[..., None, :], _FOLLOWUPS, new[..., None, :])
    return (after & ~before).any(axis=-1)


def _yield_quality(pips):
    ratios = np.divide(
        pips[..., None, :],
        _COSTS,
        where=_COSTS > 0,
        out=np.full((*pips.shape[:-1], *_COSTS.shape), np.inf),
    )
    return (
        pips.sum(axis=-1)
        + ratios.min(axis=-1) @ (1.0, 1.0, 1.7, 2.0)
        + 1.2 * (pips > 0).sum(axis=-1)
    )


@dataclass(frozen=True)
class _Forecast:
    first_quality: np.ndarray
    pair_quality: np.ndarray
    grant: np.ndarray
    rates: np.ndarray
    exclude: np.ndarray
    shocks: np.ndarray
    early_income: np.ndarray
    late_income: np.ndarray
    pips: np.ndarray
    pair_pips: np.ndarray


@lru_cache(maxsize=32)
def _forecast_board(board):
    pips, _, grant, rates, exclude, _, _, shocks = _geometry(board)
    production = board_production(board).by_site_and_roll
    early = production[:, ROLLS[:, :16]].sum(axis=2)
    pair_pips = pips[:, None] + pips
    return _Forecast(
        _yield_quality(pips),
        _yield_quality(pair_pips),
        grant,
        rates,
        exclude,
        shocks,
        early,
        production[:, ROLLS[:, 16:24]].sum(axis=2),
        pips.sum(axis=-1),
        pair_pips,
    )


def _draft(view, sites, allowed):
    """Project each rival in the remainder of the snake, sharing its taste shocks across sites."""
    board = _forecast_board(view.board)
    worlds = board.shocks.shape[1]
    forced = np.repeat(sites, worlds)
    samples = np.tile(np.arange(worlds), len(sites))
    n = len(forced)
    free = np.broadcast_to(allowed, (n, len(board.pips))).copy()
    free &= ~board.exclude[forced]
    first = np.empty((len(forced), 4), dtype=int)
    for b in view.buildings:
        first[:, b.owner] = b.vertex
    actor = view.player_id
    first[:, actor] = forced
    start = len(view.buildings)
    order = tuple((actor - _SNAKE[start] + seat) % 4 for seat in _SNAKE)
    own_pair = board.pair_quality[forced] + 2.2 * (
        board.pair_pips[forced] * (1 / np.minimum(board.rates[forced, None], board.rates) - 0.25)
    ).sum(axis=-1)
    # Only the return pick receives the public neighboring resource grant.
    own_pair += (board.grant * (0.8, 0.8, 0.5, 0.8, 0.65)).sum(axis=-1)
    for turn in range(start + 1, 8):
        seat = order[turn]
        if turn < 4:
            score = board.first_quality + 2.5 * board.shocks[turn, samples]
        elif seat == actor:
            score = own_pair
        else:
            score = board.pair_quality[first[:, seat]] + 2.5 * board.shocks[turn, samples]
        pick = np.where(free, score, -np.inf).argmax(axis=1)
        if not np.all(free[np.arange(n), pick]):
            return None
        if turn < 4:
            first[:, seat] = pick
        if seat == actor:
            second = pick
        free &= ~board.exclude[pick]
    return second.reshape(len(sites), worlds), free.reshape(len(sites), worlds, len(board.pips))


def _fallback(view, site, second, free):
    board = _forecast_board(view.board)
    road_menu = _first_road_menu(view, site)
    if not road_menu.legal_actions:
        return 0.0
    # A fresh copy prevents a hypothetical road commitment changing the live seat's plan.
    edge = DiscardValuePolicy().act(road_menu).target
    a, b = view.board.edges[edge]
    middle = b if a == site else a
    links = board_production(view.board).edges_by_neighbor[middle]
    occupied = {r.edge for r in view.roads}
    targets = [v for v, road in links.items() if v != site and road not in occupied]
    if not targets:
        return 0.0
    hands = (
        np.asarray(view.hand)
        + board.grant[second, None]
        + board.early_income[site]
        + board.early_income[second]
    )
    rates = np.minimum(board.rates[site], board.rates[second])[:, None]
    funded, remainder = _pay_expansion(hands, rates)
    values = funded.mean(axis=-1, keepdims=True) * (2 + 0.20 * board.pips[targets])
    for i, target in enumerate(targets):
        new_rates = np.minimum(rates, board.rates[target])
        if np.any(new_rates < rates):
            later_hand = (
                remainder
                + board.late_income[site]
                + board.late_income[second]
                + board.late_income[target]
            )
            unlocked = _new_port_opens_build(later_hand, rates, new_rates)
            values[:, i] += 3.0 * (funded & unlocked).mean(axis=-1)
    return float((values * free[:, targets]).max(axis=1).mean())


def choose_funded_opening(view, incumbent):
    """Rerank at most four close neural first picks by the value of a surviving, payable exit."""
    start = len(view.buildings)
    if (
        setup_stage(view) != 1
        or start >= 3
        or len(view.players) != 4
        or len(view.legal_actions) < 2
        or incumbent not in view.legal_actions
        or view.context.actor != view.player_id
        or len({b.owner for b in view.buildings}) != start
        or any(a.kind != "BUILD_SETTLEMENT" or a.target is None for a in view.legal_actions)
    ):
        return incumbent
    actor = view.player_id
    order = tuple((actor - start + seat) % 4 for seat in range(start))
    if set(order) != {b.owner for b in view.buildings}:
        return incumbent
    with torch.inference_mode():
        logits = _neural()(view).logits.numpy() / _DRAFT_TEMPERATURE
    best = view.legal_actions.index(incumbent)
    order = np.argsort(-logits, kind="stable")[:4]
    # Consider sites with at least one third of the incumbent's calibrated selection odds.
    choices = [i for i in order if logits[i] >= logits[best] - np.log(3)]
    if len(choices) < 2 or best not in choices:
        return incumbent
    sites = [view.legal_actions[i].target for i in choices]
    allowed = np.zeros(len(view.board.vertices), dtype=bool)
    allowed[[a.target for a in view.legal_actions]] = True
    result = _draft(view, sites, allowed)
    if result is None:
        return incumbent
    seconds, free = result
    scores = {
        i: float(logits[i]) + 0.9 * _fallback(view, site, ret, ends)
        for i, site, ret, ends in zip(choices, sites, seconds, free, strict=True)
    }
    # A small margin favors the neural pick near equivalent counterfactuals.
    scores[best] += 0.12
    return view.legal_actions[max(choices, key=scores.__getitem__)]


class FundedOpeningPlanner(DiscardValuePolicy):
    """Apply the funded-exit evaluation only to an initial settlement decision."""

    def __init__(self):
        super().__init__()
        self.identity += "+funded-opening"
        self.research_changes = Counter()

    def act(self, view):
        incumbent = super().act(view)
        if view.context.kind != "BUILD_INITIAL_SETTLEMENT":
            return incumbent
        choice = choose_funded_opening(view, incumbent)
        if choice != incumbent:
            self.research_changes["funded_opening"] += 1
        return choice
