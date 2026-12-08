"""Reconsider late purchases by counting who can finish first over one table rotation."""

from dataclasses import replace

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Building, Observation
from ..incoming_trade_risk import point_build_options
from .immediate_turn_win import immediate_win_action
from .public_turn_planner import _context_supported
from .race_to_ten import _trail_length
from .road_plan_value import board_production, maritime_ratios
from .v9_robber import _buy, _hands_and_steals, _income_by_tile, _worlds
from .v9_search import CARD, CITY, SITE, WAIT, _cards

_ROOTS = {CITY, SITE, CARD, WAIT}
_STANDARD = RulesConfig.standard()
# Match the twelve shared card worlds from V9 with twelve different dice/hand scenarios.
_WORLD_ROWS = np.arange(1, 36, 3)
_MIN_NET_WINS = 2


def _after_root(view, action):
    """Account for the root's payment, new production and any Longest Road cut."""
    if action.kind == WAIT:
        return view
    cost = PUBLIC_BUILD_COSTS[action.kind]
    hand = tuple(n - c for n, c in zip(view.hand, cost))
    bank = None if view.bank is None else tuple(n + c for n, c in zip(view.bank, cost))
    buildings = view.buildings
    players = {p.player_id: p for p in view.players}
    actor = view.player_id
    p = players[actor]
    if action.kind == CITY:
        buildings = tuple(
            replace(b, level=2) if b.vertex == action.target else b for b in buildings
        )
        players[actor] = replace(
            p,
            victory_points=p.victory_points + 1,
            cities_left=p.cities_left - 1,
            settlements_left=p.settlements_left + 1,
        )
    elif action.kind == SITE:
        buildings = (*buildings, Building(action.target, actor))
        players[actor] = replace(
            p, victory_points=p.victory_points + 1, settlements_left=p.settlements_left - 1
        )
        # A settlement cutting another seat's trail can transfer or remove its two points.
        for rival in view.players:
            if rival.player_id == actor:
                continue
            edges = [view.board.edges[r.edge] for r in view.roads if r.owner == rival.player_id]
            if sum(action.target in edge for edge in edges) >= 2:
                blocked = frozenset(b.vertex for b in buildings if b.owner != rival.player_id)
                players[rival.player_id] = replace(
                    rival, longest_road=_trail_length(tuple(edges), blocked)
                )
        longest = max(q.longest_road for q in players.values())
        leaders = [q for q in players.values() if longest >= 5 and q.longest_road == longest]
        holder = next((q.player_id for q in leaders if q.has_longest_road), None)
        if len(leaders) == 1:
            holder = leaders[0].player_id
        for seat, q in players.items():
            if q.has_longest_road != (holder == seat):
                players[seat] = replace(
                    q,
                    has_longest_road=holder == seat,
                    victory_points=q.victory_points + (2 if holder == seat else -2),
                )
    return replace(view, hand=hand, bank=bank, buildings=buildings, players=tuple(players.values()))


def _can_pay(hands, cost, ratios, bank):
    balance = hands - cost
    missing = np.maximum(0, -balance)
    possible = (np.maximum(0, balance) // ratios).sum(axis=1) >= missing.sum(axis=1)
    if bank is not None:
        possible &= (missing <= bank).all(axis=1)
    return possible


def _produce(hands, bank, by_roll, tiles, numbers, blocked, rolls, discard_limit):
    payout = by_roll[rolls] - (numbers[blocked] == rolls)[:, None, None] * tiles[blocked]
    if bank is not None:
        demand = payout.sum(axis=1)
        available = demand <= bank
        payout = payout * available[:, None, :]
        bank -= demand * available
    hands += payout
    # A cheap proportional discard for sampled hands. Each seat returns exactly half.
    for world, seat in zip(*np.where((rolls[:, None] == 7) & (hands.sum(axis=2) > discard_limit))):
        h = hands[world, seat]
        loss = h // 2
        extra = int(h.sum() // 2 - loss.sum())
        loss[np.flatnonzero(h % 2)[:extra]] += 1
        h -= loss
        if bank is not None:
            bank[world] += loss


def _finish_chances(view, action, hands, faces, rival_knights, rival_vp, rivals, model_rivals):
    root = _after_root(view, action)
    worlds = len(hands)
    rows = np.arange(worlds)
    hands = hands.copy()
    hands[:, view.player_id] = root.hand
    bank = None if root.bank is None else np.tile(root.bank, (worlds, 1))
    position = np.zeros(worlds, dtype=int)
    points = {q.player_id: np.full(worlds, q.victory_points) for q in root.players}
    points[view.player_id] += view.development[4]
    knights = {view.player_id: np.full(worlds, view.development[0])}
    for i, rival in enumerate(rivals):
        points[rival.player_id] += rival_vp[:, i]
        knights[rival.player_id] = rival_knights[:, i]
    if action.kind == CARD:
        points[view.player_id] += faces[:, 0] == 4
        knights[view.player_id] += faces[:, 0] == 0
        position += 1

    board = board_production(root.board)
    players = {p.player_id: p for p in root.players}
    tiles = _income_by_tile(root)
    numbers = np.array([tile.number for tile in root.board.tiles])
    by_roll = np.zeros((13, 4, 5), dtype=int)
    np.add.at(by_roll, numbers, tiles)
    dice, ranks = _worlds()
    blocked = np.full(worlds, root.robber_tile)
    goal = root.rules.victory_points
    finished = points[view.player_id] >= goal
    if action.kind != WAIT:
        ratios = maritime_ratios(
            board.ports, (b.vertex for b in root.buildings if b.owner == view.player_id)
        )
        for cost, gain in point_build_options(root, view.player_id):
            finished |= (points[view.player_id] + gain >= goal) & _can_pay(
                hands[:, view.player_id], cost, ratios, bank
            )
    alive = ~finished
    army_holder = np.full(
        worlds, next((p.player_id for p in root.players if p.has_largest_army), -1)
    )
    played = {p.player_id: np.full(worlds, p.played_knights) for p in root.players}
    for step in range(1, 5):
        seat = (root.player_id + step) % 4
        roll = dice[_WORLD_ROWS, step - 1]
        _produce(
            hands, bank, by_roll, tiles, numbers, blocked, roll, root.rules.robber_discard_threshold
        )
        if len(tiles) > 1:
            other = (ranks[step, _WORLD_ROWS] * (len(tiles) - 1)).astype(int)
            blocked = np.where(roll == 7, other + (other >= blocked), blocked)
        if not model_rivals and seat != root.player_id:
            continue
        threshold = np.maximum(3, 1 + np.maximum.reduce([played[q] for q in players if q != seat]))
        claim = (army_holder != seat) & (played[seat] + 1 >= threshold) & (knights[seat] > 0)
        for other in players:
            points[other] -= 2 * (claim & (army_holder == other))
        army_holder[claim] = seat
        played[seat] += claim
        points[seat] += 2 * claim
        total = points[seat]
        ratios = maritime_ratios(board.ports, (b.vertex for b in root.buildings if b.owner == seat))
        best = np.zeros(worlds, dtype=int)
        for cost, gain in point_build_options(root, seat):
            if (total + gain >= goal).any():
                best = np.maximum(best, gain * _can_pay(hands[:, seat], cost, ratios, bank))
        won = total + best >= goal
        if faces.shape[1]:
            # Buy a blind point when it could finish and a guaranteed building cannot.
            # Select the draw before revealing its face and advance the shared deck.
            can_draw = ~won & (total + 1 == goal) & (position < faces.shape[1])
            can_draw &= _can_pay(hands[:, seat], PUBLIC_BUILD_COSTS[CARD], ratios, bank)
            won |= can_draw & (faces[rows, position.clip(max=faces.shape[1] - 1)] == 4)
            position += can_draw
            if can_draw.any():
                hand = hands[:, seat]
                _, remaining = _buy(hand, PUBLIC_BUILD_COSTS[CARD], ratios, bank)
                if bank is not None:
                    bank[can_draw] += (hand - remaining)[can_draw]
                hand[can_draw] = remaining[can_draw]
        if seat == root.player_id:
            finished |= alive & won
        else:
            alive &= ~won
    return int(finished.sum())


def race_scores(view: Observation, incumbent_action: Action, *, model_rivals: bool = True):
    """Counts of witnessed first finishes for the incumbent and a small legal challenger slate."""
    if (
        incumbent_action.kind not in _ROOTS
        or not _context_supported(view)
        or view.rules != _STANDARD
        or {p.player_id for p in view.players} != set(range(4))
        or not 7 <= view.own_victory_points < view.rules.victory_points
        or incumbent_action not in view.legal_actions
        or immediate_win_action(view) is not None
    ):
        return {}
    draw = next((a for a in view.legal_actions if a.kind == CARD), None)
    if draw is None:
        return {}
    choices = [incumbent_action, draw]
    quality = board_production(view.board).pips.sum(axis=1)
    for kind in (CITY, SITE):
        options = [a for a in view.legal_actions if a.kind == kind]
        if options and incumbent_action.kind != kind:
            choices.append(max(options, key=lambda a: (quality[a.target], -a.target)))
    choices = tuple(dict.fromkeys(choices))
    if len(choices) < 2:
        return {}
    rivals = [p for p in view.players if p.player_id != view.player_id]
    faces, rival_knights, rival_vp = _cards(view, rivals)
    if not faces.shape[1]:
        return {}
    hands = np.empty((len(_WORLD_ROWS), 4, 5), dtype=int)
    for p in view.players:
        sampled, _ = _hands_and_steals(view, p)
        if sampled is None:
            return {}
        hands[:, p.player_id] = sampled[_WORLD_ROWS]
    return {
        a: _finish_chances(view, a, hands, faces, rival_knights, rival_vp, rivals, model_rivals)
        for a in choices
    }


def choose_race_action(
    view: Observation, incumbent_action: Action, *, model_rivals: bool = True
) -> Action:
    scores = race_scores(view, incumbent_action, model_rivals=model_rivals)
    if not scores:
        return incumbent_action
    best = max(scores, key=lambda a: (scores[a], a == incumbent_action))
    return best if scores[best] - scores[incumbent_action] >= _MIN_NET_WINS else incumbent_action
