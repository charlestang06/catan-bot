"""Bounded, public certificates for a card plus a deterministic scoring suffix."""

import runpy
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path

from colonist_rl.board import RulesConfig
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES, Action
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported, _PublicContract
from colonist_rl.planner.race_to_ten import _as_intention, _PublicRace
from colonist_rl.planner.road_building_finish import find_road_building_finish
from colonist_rl.planner.turn_win_search import _can_finish, _Position, _project, search_turn_win

HERE = Path(__file__).resolve().parent
OLD = runpy.run_path(str(HERE.parents[1] / "v8-strategic-continuations/plenty/study.py"))
PLENTY = "PLAY_YEAR_OF_PLENTY"
MONOPOLY = "PLAY_MONOPOLY"
KNIGHT = "PLAY_KNIGHT_CARD"
STANDARD = RulesConfig.standard()


@dataclass(frozen=True)
class Proof:
    path: tuple[Action, ...]
    source: str
    guaranteed_gain: int
    bank_lower: tuple[int, ...]


def card_choices(view):
    if (
        not 6 <= view.own_victory_points < 10
        or not _context_supported(view)
        or view.context.has_played_development_card
        or view.rules != STANDARD
        or {p.player_id for p in view.players} != set(range(4))
    ):
        return ()
    own = next(p for p in view.players if p.player_id == view.player_id)
    threshold = max(3, *(p.played_knights + 1 for p in view.players if p != own))
    army = not own.has_largest_army and own.played_knights + 1 >= threshold
    return tuple(
        a for a in view.legal_actions if a.kind in (PLENTY, MONOPOLY) or (army and a.kind == KNIGHT)
    )


def already_winning(view, stock, finisher):
    return bool(
        finisher.certified_action is stock
        or immediate_win_action(view)
        or find_road_building_finish(view)
        or search_turn_win(view).proof
    )


def grant(card):
    return tuple((card.resource, card.second_resource).count(r) for r in RESOURCES)


def public_bank(view, initial, choices):
    """Conservative per-type intervals. Ledger means/particles never enter the proof."""
    opponents = [p for p in view.players if p.player_id != view.player_id]
    by_seat = {b.player_id: b for b in view.beliefs}
    lots = [grant(a) for a in choices if a.kind == PLENTY]
    lower, upper = [], []
    for i, n in enumerate(view.rules.bank_resources):
        rival_min = sum(by_seat[p.player_id].lower[i] for p in opponents if p.player_id in by_seat)
        rival_max = sum(
            by_seat[p.player_id].upper[i] if p.player_id in by_seat else p.resource_count
            for p in opponents
        )
        outside_hand = n - view.hand[i]
        lower.append(max([initial.bank_lower[i], outside_hand - rival_max, *(v[i] for v in lots)]))
        upper.append(min(initial.bank_upper[i], outside_hand - rival_min))
    total = sum(view.rules.bank_resources) - sum(p.resource_count for p in view.players)
    lo = tuple(max(l, total - sum(upper) + u) for l, u in zip(lower, upper, strict=True))
    hi = tuple(min(u, total - sum(lower) + l) for l, u in zip(lower, upper, strict=True))
    if any(l < 0 or l > u for l, u in zip(lo, hi, strict=True)) or not sum(lo) <= total <= sum(hi):
        raise _PublicContract("contradictory bank intervals")
    return replace(initial, bank_lower=lo, bank_upper=hi)


def paid_suffix(turn, state):
    initial = _Position(state, turn.holder)
    queue = deque([(initial, ())])
    # The same position may be reached with fewer actions through another route.
    depth = {initial: 0}
    examined = 0
    while queue:
        pos, route = queue.popleft()
        if not _can_finish(turn, pos):
            continue
        s = pos.state
        shape = turn._geometry(s.buildings, s.roads)
        for kind, stock, targets in (
            ("BUILD_CITY", s.cities_left, shape.cities),
            ("BUILD_SETTLEMENT", s.settlements_left, shape.sites),
            ("BUILD_ROAD", s.roads_left, shape.edges),
        ):
            if not stock or not targets:
                continue
            funding = turn._fund(s, PUBLIC_BUILD_COSTS[kind])
            if funding is None or len(route) + len(funding) + 1 > 5:
                continue
            funded = pos
            for step in funding:
                funded = _project(turn, funded, step)
                if funded is None:
                    break
            if funded is None:
                continue
            prefix = (*route, *map(_as_intention, funding))
            for target in targets:
                examined += 1
                if examined > 192:
                    return ()
                step = PlannedStep(kind, target)
                after = _project(turn, funded, step)
                if after is None:
                    continue
                path = (*prefix, _as_intention(step))
                if turn.points(after.state, after.holder) >= turn.target:
                    return path
                if len(path) < min(5, depth.get(after, 6)):
                    depth[after] = len(path)
                    queue.append((after, path))
    return ()


def enhanced(view, choices, stock):
    try:
        turn = _PublicRace(view)
        state = public_bank(view, turn.initial, choices)
    except _PublicContract:
        return None
    for card in sorted(choices, key=lambda a: a != stock):
        if card.kind == PLENTY:
            receipt = grant(card)
            if not 1 <= sum(receipt) <= 2:
                continue
            after = replace(
                state,
                hand=tuple(h + r for h, r in zip(state.hand, receipt, strict=True)),
                bank_lower=tuple(x - r for x, r in zip(state.bank_lower, receipt, strict=True)),
                bank_upper=tuple(x - r for x, r in zip(state.bank_upper, receipt, strict=True)),
            )
            gain = sum(receipt)
        elif card.kind == MONOPOLY:
            i = RESOURCES.index(card.resource)
            gain = view.rules.bank_resources[i] - state.hand[i] - state.bank_upper[i]
            if not gain:
                continue
            hand = list(state.hand)
            hand[i] += gain
            after = replace(state, hand=tuple(hand))
        else:
            # The forced robber move cannot remove cards from its own player.
            # Ignore any resource stolen, even if the victim is publicly forced.
            gain = 0
            after = replace(state, building_point_gain=state.building_point_gain + 2)
        path = paid_suffix(turn, after)
        if path:
            return Proof((card, *path), card.kind, gain, state.bank_lower)
    return None


def prior_proof(view, stock):
    route = OLD["prove"](view, stock)
    if route:
        return Proof(route, "previous_year_of_plenty", sum(grant(route[0])), ())
    return None
