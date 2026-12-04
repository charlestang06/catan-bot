"""Price legal economic decisions by time to ten along three competing purchase strategies."""

from collections import Counter

import numpy as np

from ..board import RulesConfig
from ..dynamic_trade_policy import _Purchases
from .destination_roads import _routes
from .immediate_turn_win import immediate_win_action
from .public_turn_planner import _context_supported
from .road_plan_value import board_production, maritime_ratios
from .turn_win_search import search_turn_win
from .v9_discard_policy import DiscardValuePolicy
from .v9_learned import COST
from .v9_planning import _award_edges
from .v9_search import BANK, CARD, CITY, KINDS, ROAD, SITE, WAIT, _cards, _positions

_STANDARD = RulesConfig.standard()
# Expansion, balanced, and card-heavy future play. Compare the mean across blind draws first.
_STYLES = np.array([[1.30, 1.25, 0.65, 0.90], [1.00, 1.0, 1.0, 1.0], [0.90, 0.80, 1.50, 1.0]])
_TURNS = 24.0
_EPS = 1e-8


def _roots(view, incumbent, own, rivals, board):
    actions = [a for a in view.legal_actions if a.kind in KINDS]
    if len(actions) <= 8:
        return actions
    root = {incumbent}
    for kind in (WAIT, CARD, CITY, SITE):
        choices = [a for a in actions if a.kind == kind]
        if kind in (CITY, SITE):
            choices.sort(key=lambda a: -board.pips[a.target].sum())
        root.update(choices[:2])
    roads = [a for a in actions if a.kind == ROAD]
    if roads:
        target = max(5, max(p.longest_road for p in rivals) + 1)
        award = (
            {}
            if own.has_longest_road
            else _award_edges(
                view.board, view.buildings, view.roads, view.player_id, target, own.roads_left
            )
        )
        witnesses = [a for a in roads if a.target in award]
        if witnesses:
            root.add(min(witnesses, key=lambda a: award[a.target]))
        quality = Counter()
        for site, paths in _routes(view, min(own.roads_left, 2)).items():
            for path in paths:
                if path:
                    quality[path[0]] = max(quality[path[0]], board.pips[site].sum() / len(path))
        if quality:
            root.add(max(roads, key=lambda a: quality[a.target]))
    banks = [a for a in actions if a.kind == BANK]
    if banks:
        purchase = _Purchases(view, view.player_id)
        values = purchase.evaluate(
            np.array([np.array(view.hand) - a.give + a.receive for a in banks])
        )
        root.update(banks[i] for i in np.argsort(-values, kind="stable")[:2])
    return [a for a in actions if a in root]


def _can_pay(cash, cost, ratios):
    balance = cash - cost
    missing = np.maximum(0, np.ceil(-balance - _EPS)).sum(axis=-1)
    credit = np.floor(np.maximum(0, balance + _EPS) / ratios).sum(axis=-1)
    return missing <= credit


def _arrivals(hand, rates, costs, ratio):
    """Whole-turn funding time with discrete port lots. 32 is beyond our horizon."""
    hand, rates, ratio = hand[:, None, :], rates[:, None, :], ratio[:, None, :]
    hi = np.full(costs.shape[:2], 32, dtype=np.int32)
    lo = np.full_like(hi, -1)
    for _ in range(6):
        mid = (hi + lo) // 2
        possible = _can_pay(hand + mid[:, :, None] * rates, costs, ratio)
        hi = np.where(possible, mid, hi)
        lo = np.where(possible, lo, mid)
    return np.maximum(0, hi)


def _debit(hand, costs, ratios, rates):
    balance = hand - costs
    missing = np.maximum(0, np.ceil(-balance - _EPS)).astype(int)
    cash = balance + missing
    short = missing.sum(1)
    for i in range(int(short.max(initial=0))):
        rows = np.flatnonzero(short > i)
        donor = np.argmax(
            np.where(
                cash[rows] + _EPS >= ratios[rows], 9 - ratios[rows] + 0.15 * rates[rows], -100
            ),
            axis=1,
        )
        cash[rows, donor] -= ratios[rows, donor]
    return np.maximum(0, cash)


def _rival_clock(view, rivals, board):
    deadlines = []
    for rival in rivals:
        pips = sum(
            board.pips[b.vertex].sum() * b.level
            for b in view.buildings
            if b.owner == rival.player_id
        )
        expected_vp = rival.victory_points + min(1.4, 0.22 * rival.development_count)
        deadlines.append(
            max(1.0, (10 - expected_vp) * 3.7 / (0.55 + pips / 22) - 0.16 * rival.resource_count)
        )
    return min(deadlines)


def _finish_scores(view, choices, own, rivals, board):
    states, _ = _positions(view, choices, own, rivals)
    faces, _, _ = _cards(view, rivals)
    if np.all(np.array(view.hand) >= COST[CARD]) and not any(
        a.kind == CARD for a in view.legal_actions
    ):
        faces = faces[:, :0]
    # Common deck scenarios for every legal root and strategy. Sorting by the first
    # face and taking alternate ranks keeps this smaller sample stratified.
    worlds = (
        np.argsort(faces[:, 0], kind="stable")[::2]
        if faces.shape[1]
        else np.arange(0, len(faces), 2)
    )
    n = len(worlds)
    m = len(states)
    state = np.repeat(np.arange(m), len(_STYLES) * n)
    style = np.tile(np.repeat(np.arange(len(_STYLES)), n), m)
    world = np.tile(worlds, m * len(_STYLES))
    row = np.arange(len(state))
    sites = np.full((m, 5), len(board.pips), int)
    distance = np.full((m, 5), 99, int)
    reach = np.zeros((m, len(board.pips) + 1), bool)
    income = np.zeros((m, 5))
    initial_ratios = []
    for j, s in enumerate(states):
        g = s.geometry
        count = len(g.sites)
        sites[j, :count] = g.sites
        distance[j, :count] = g.distances
        reach[j, g.cities] = True
        income[j] = sum((board.pips[b.vertex] * b.level for b in g.homes), start=np.zeros(5))
        initial_ratios.append(g.ratios)
    site = sites[state]
    distance = distance[state]
    reach = reach[state]
    # Four rolls per buying turn. Allow for ordinary robber/discard losses over this horizon.
    vertex_rates = np.vstack([board.pips, np.zeros(5)]) * 0.91 / 9
    rates = income[state] * 0.91 / 9
    ratios = np.asarray(initial_ratios)[state]
    scores = np.asarray([s.points for s in states], float)[state]
    hand = np.asarray([s.hand for s in states], float)[state]
    time = np.zeros(len(row))
    wait = np.array([s.action.kind == WAIT for s in states])[state]
    time[wait] = 1
    hand[wait] += rates[wait]
    port = np.asarray([maritime_ratios(board.ports, [v]) for v in range(len(vertex_rates))])
    costs = np.empty((len(row), 4, 5))
    slots = np.array([s.city_stock for s in states])[state]
    villages = np.array([s.site_stock for s in states])[state]
    roads = np.array([s.road_stock for s in states])[state]
    award = np.array([s.award_distance for s in states])[state]
    at = np.zeros(len(row), int)
    drawn = np.zeros(len(row), int)
    held = np.full(len(row), view.development[0])
    deadline = np.full(len(row), float(held[0]))
    target = max(3, max(r.played_knights for r in rivals) + 1) - own.played_knights
    army = np.full(len(row), own.has_largest_army)
    projected_army = np.full(len(row), np.inf)
    held_road = np.full(len(row), view.development[3])
    time_of_roads = np.full(
        len(row), float(not any(a.kind == "PLAY_ROAD_BUILDING" for a in view.legal_actions))
    )
    resource_card = np.full(len(row), sum(view.development[1:3]))
    time_of_resources = np.full(
        len(row),
        float(
            not any(a.kind in ("PLAY_YEAR_OF_PLENTY", "PLAY_MONOPOLY") for a in view.legal_actions)
        ),
    )
    next_special = np.full(len(row), float(view.context.has_played_development_card))
    pile = faces.shape[1]
    terminal = np.full(len(row), np.inf)
    race = _rival_clock(view, rivals, board)
    point_chance = (faces == 4).mean() if pile else 0
    knight_chance = (faces == 0).mean() if pile else 0

    def draw(mask):
        ix = row[mask & (drawn < pile)]
        if len(ix):
            face = faces[world[ix], drawn[ix]]
            drawn[ix] += 1
            scores[ix] += face == 4
            knights = ix[face == 0]
            held[knights] += 1
            deadline[knights] = np.maximum(deadline[knights] + 1, time[knights] + 1)
            acquired = knights[(held[knights] >= target) & ~army[knights]]
            projected_army[acquired] = np.minimum(deadline[acquired], projected_army[acquired])
            free = ix[face == 3]
            held_road[free] += 1
            time_of_roads[free] = time[free] + 1
            liquid = ix[(face == 1) | (face == 2)]
            resource_card[liquid] += 1
            time_of_resources[liquid] = time[liquid] + 1

    projected_army[(held >= target) & ~army] = max(1, target)
    draw(np.array([a.kind == CARD for a in choices])[state])
    for _ in range(16):
        active = (scores < 10) & (time < _TURNS) & ~np.isfinite(terminal)
        armed = active & ~army & (projected_army <= time)
        scores[armed] += 2
        army |= armed
        terminal = np.where((scores >= 10) & ~np.isfinite(terminal), time, terminal)
        active &= scores < 10
        if not active.any():
            break
        # Knights are scheduled on consecutive future turns. The other development
        # effects share one activation slot per turn.
        special_ok = (time >= next_special) & ((time == 0) | (time > deadline))
        liquid = active & (resource_card > 0) & (time >= time_of_resources) & special_ok
        if liquid.any():
            ix = row[liquid]
            for _pick in range(2):
                choice = np.argmax(
                    (COST[CITY] + COST[CARD] - hand[ix]) / (0.45 + rates[ix]), axis=1
                )
                hand[ix, choice] += 1
            resource_card[ix] -= 1
            time_of_resources[ix] = time[ix] + 1
            next_special[ix] = time[ix] + 1
        weight = np.array([0.88, 0.88, 1.02, 1.18, 1.19]) + 0.45 / (0.5 + rates)
        city_value = weight @ vertex_rates.T
        city = np.argmax(np.where(reach, city_value, -1), axis=1)
        loc = site[row, at]
        d = distance[row, at]
        free = 2 * ((held_road > 0) & (time >= time_of_roads) & special_ok & ~liquid)
        costs[:, 0] = COST[CITY]
        costs[:, 1] = COST[SITE] + np.maximum(0, d - free)[:, None] * COST[ROAD]
        costs[:, 2] = COST[CARD]
        costs[:, 3] = np.maximum(0, award - free)[:, None] * COST[ROAD]
        speed = _arrivals(hand, rates, costs, ratios)
        allowed = np.stack(
            (
                (slots > 0) & reach.any(1),
                (villages > 0) & (d <= roads) & (loc < len(board.pips)),
                drawn < pile,
                (award > 0) & (award <= roads),
            ),
            axis=1,
        )
        missing = np.maximum(1, target - held)
        card_worth = point_chance + 0.21 + (~army & (held < target)) * 1.8 * knight_chance / missing
        remaining = np.minimum(5, np.maximum(0.4, 10 - scores - 1))
        city_growth = city_value[row, city]
        site_growth = city_value[row, loc]
        port_gain = (rates * (1 / np.minimum(ratios, port[loc]) - 1 / ratios)).sum(1)
        benefit = (
            np.stack(
                (
                    1 + 0.20 * remaining * city_growth,
                    1 + remaining * (0.20 * site_growth + 0.30 * port_gain),
                    card_worth,
                    2 - 0.10 * np.minimum(3, award),
                ),
                axis=1,
            )
            * _STYLES[style]
        )
        estimate = (speed + 0.25 + 0.14 * costs.sum(axis=-1)) / np.maximum(0.05, benefit)
        decision = np.argmin(np.where(allowed, estimate, np.inf), axis=1)
        dt = speed[row, decision]
        t1 = time + dt
        wait_army = active & ~army & (scores + 2 >= 10) & (projected_army <= t1)
        terminal[wait_army] = projected_army[wait_army]
        active &= ~wait_army
        buy = active & allowed.any(1) & (t1 <= _TURNS)
        time[active & ~buy] = _TURNS
        if not buy.any():
            break
        ix = row[buy]
        time[ix] = t1[ix]
        hand[ix] = _debit(
            hand[ix] + rates[ix] * dt[ix, None], costs[ix, decision[ix]], ratios[ix], rates[ix]
        )
        bcity = ix[decision[ix] == 0]
        bsite = ix[decision[ix] == 1]
        baward = ix[decision[ix] == 3]
        scores[bcity] += 1
        reach[bcity, city[bcity]] = False
        slots[bcity] -= 1
        villages[bcity] += 1
        rates[bcity] += vertex_rates[city[bcity]]
        scores[bsite] += 1
        reach[bsite, loc[bsite]] = True
        villages[bsite] -= 1
        at[bsite] += 1
        rates[bsite] += vertex_rates[loc[bsite]]
        ratios[bsite] = np.minimum(ratios[bsite], port[loc[bsite]])
        roads[bsite] -= d[bsite]
        spend_road_card = bsite[(d[bsite] > 0) & (free[bsite] > 0)]
        held_road[spend_road_card] -= 1
        next_special[spend_road_card] = time[spend_road_card] + 1
        scores[baward] += 2
        roads[baward] -= award[baward]
        spend_road_card = baward[free[baward] > 0]
        held_road[spend_road_card] -= 1
        next_special[spend_road_card] = time[spend_road_card] + 1
        award[baward] = 0
        draw(buy & (decision == 2))
        terminal = np.where((scores >= 10) & ~np.isfinite(terminal), time, terminal)
    eta = np.where(np.isfinite(terminal), terminal, _TURNS + 2.8 * np.maximum(0, 10 - scores))
    eta = np.minimum(
        eta, np.where(~army & (scores + 2 >= 10), np.maximum(time, projected_army), np.inf)
    )
    reward = 1 / (1 + np.exp(np.clip((eta - race) / 3.5, -30, 30))) - 0.026 * eta
    values = reward.reshape(m, len(_STYLES), n).mean(axis=-1).max(axis=1)
    return dict(zip(choices, map(float, values), strict=True))


def choose_finish_economy(view, incumbent):
    if (
        view.rules != _STANDARD
        or not _context_supported(view)
        or incumbent.kind not in KINDS
        or not 3 <= view.own_victory_points <= 8
        or len(view.players) != 4
        or not any(b.owner == view.player_id for b in view.buildings)
        or sum(a.kind in KINDS for a in view.legal_actions) < 2
        or incumbent not in view.legal_actions
        or immediate_win_action(view) is not None
    ):
        return incumbent
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    board = board_production(view.board)
    choices = _roots(view, incumbent, own, rivals, board)
    if len(choices) < 2:
        return incumbent
    values = _finish_scores(view, choices, own, rivals, board)
    best = max(choices, key=lambda a: (values[a], a == incumbent))
    if values[best] < values[incumbent] + 0.047:
        return incumbent
    if view.own_victory_points >= 6 and search_turn_win(view).proof is not None:
        return incumbent
    return best


class FinishEconomyPlanner(DiscardValuePolicy):
    def __init__(self):
        super().__init__()
        self.identity += "+finish-economy"
        self.research_changes = Counter()

    def act(self, view):
        incumbent = super().act(view)
        if self._finisher.certified_action is incumbent:
            return incumbent
        chosen = choose_finish_economy(view, incumbent)
        if chosen != incumbent and not self._safe(view):
            self.research_changes[f"{incumbent.kind}_to_{chosen.kind}"] += 1
            return chosen
        return incumbent
