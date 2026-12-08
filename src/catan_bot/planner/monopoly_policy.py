"""Public-information timing and resource choice for a playable Monopoly."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from math import comb

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, ZERO, Action, Observation, PublicPlayer
from .hidden_vp import holding_log_weight, vp_count_distribution
from .hidden_vp import unseen_development as _unseen_development
from .public_turn_planner import ProjectedTurn, _context_supported, _PublicContract
from .race_to_ten import _dice_paths, _PublicRace
from .road_award_defense import _hand_bounds

_MONOPOLY = "PLAY_MONOPOLY"
_EARLY_POINT_GAP = 4
_MINIMUM_HAUL = 3
_RISK_MARGIN = 0.10
_DEVELOPMENT_COST = PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"]


def _public_world(view: Observation):
    """A representative allocation consistent with hand totals and the observed bank."""
    hands = {view.player_id: view.hand}
    for rival in view.players:
        if rival.player_id == view.player_id:
            continue
        _, hand = _hand_bounds(view, rival)
        if sum(hand) != rival.resource_count:
            return None
        hands[rival.player_id] = hand
    bank = tuple(
        supply - sum(hand[i] for hand in hands.values())
        for i, supply in enumerate(view.rules.bank_resources)
    )
    if min(bank) < 0 or (view.bank is not None and bank != view.bank):
        return None
    return hands, bank


def _development_points(
    view: Observation,
    rival: PublicPlayer,
    unseen: tuple[int, int, int],
    *,
    holding_time: bool = False,
) -> dict[int, float]:
    """Estimate hidden VP and an Army claim from mutually exclusive cards."""
    victory, knights, other = unseen
    count = rival.development_count
    if count <= 0 or count > sum(unseen):
        return {0: 1.0}
    holder = next((p for p in view.players if p.has_largest_army), None)
    needed = 3 if holder is None else max(3, holder.played_knights + 1)
    can_claim = not rival.has_largest_army and rival.played_knights + 1 >= needed
    weight = holding_log_weight(view.events, rival.player_id, count) if holding_time else 0.0
    points = Counter()
    for hidden, mass in enumerate(vp_count_distribution(victory, knights + other, count, weight)):
        if not mass:
            continue
        # Once VPs are assigned, only the remaining slots can supply a Knight for Army.
        slots = count - hidden
        without_claim = comb(other, slots) / comb(knights + other, slots) if can_claim else 1.0
        points[hidden] += mass * without_claim
        points[hidden + 2] += mass * (1.0 - without_claim)
    return {bonus: mass for bonus, mass in points.items() if mass}


@dataclass(frozen=True)
class _RivalForecast:
    race: _PublicRace
    rolls: Counter[tuple[int, ...]]
    development_points: dict[int, float]

    def risk(self, state: ProjectedTurn) -> float:
        road_possible = 2 if self.race.holder != self.race.actor and state.roads_left else 0
        maximum_bonus = max(self.development_points) + road_possible
        risk = 0.0
        for rolls, weight in self.rolls.items():
            future = self.race._roll(state, rolls)
            if (
                self.race.own.victory_points + maximum_bonus + sum(future.hand) // 4
                < self.race.target
            ):
                continue
            after, holder, _ = self.race._turn(future, self.race.holder, frozenset())
            points = self.race.points(after, holder)
            risk += weight * sum(
                probability
                for bonus, probability in self.development_points.items()
                if points + bonus >= self.race.target
            )
        return risk / self.rolls.total()


def _rival_forecasts(view: Observation, hands, *, holding_time: bool = False):
    unseen = _unseen_development(view)
    forecasts = []
    for rival in view.players:
        if rival.player_id == view.player_id:
            continue
        perspective = replace(
            view,
            player_id=rival.player_id,
            hand=hands[rival.player_id],
            development=ZERO,
            legal_actions=(),
        )
        distance = (rival.player_id - view.player_id) % len(view.players)
        rolls = Counter(trajectory[0][:distance] for trajectory in _dice_paths())
        forecasts.append(
            _RivalForecast(
                _PublicRace(perspective),
                rolls,
                _development_points(view, rival, unseen, holding_time=holding_time),
            )
        )
    return forecasts


@dataclass(frozen=True)
class _Payoff:
    points: int
    production: float
    can_buy_development: bool
    risk: float
    haul: int

    @property
    def build_value(self):
        return self.points, self.production, self.can_buy_development


def _payoff(race: _PublicRace, forecasts, hands, bank, resource: int | None) -> _Payoff:
    hand = hands[race.actor]
    haul = 0
    if resource is not None:
        haul = sum(cards[resource] for seat, cards in hands.items() if seat != race.actor)
        hand = tuple(n + (haul if i == resource else 0) for i, n in enumerate(hand))
    state = replace(race.initial, hand=hand, bank_lower=bank, bank_upper=bank)
    after, holder, _ = race._turn(state, race.holder, frozenset())
    points = race.points(after, holder)
    production = sum(
        b.level * race.vertex_pips[b.vertex] for b in after.buildings if b.owner == race.actor
    )
    risk = 0.0
    if points < race.target:
        for forecast in forecasts:
            remaining = tuple(
                0 if i == resource else n for i, n in enumerate(hands[forecast.race.actor])
            )
            rival_state = replace(
                forecast.race.initial,
                hand=remaining,
                bank_lower=after.bank_lower,
                bank_upper=after.bank_upper,
            )
            # Sum rival risks so an unchanged leader cannot mask another threat.
            risk += forecast.risk(rival_state)
    can_buy = (
        race.view.development_cards_remaining != 0
        and race._fund(after, _DEVELOPMENT_COST) is not None
    )
    return _Payoff(points, production, can_buy, risk, haul)


def choose_monopoly(
    view: Observation,
    incumbent: Action,
    ordinary: Callable[[Observation], Action],
    *,
    holding_time: bool = False,
) -> Action:
    """Rerank an incumbent Monopoly or take a normal turn while saving it."""
    if (
        incumbent.kind != _MONOPOLY
        or not _context_supported(view)
        or view.rules != RulesConfig.standard()
        or {p.player_id for p in view.players} != set(range(4))
        or not any(action.kind == "END_TURN" for action in view.legal_actions)
    ):
        return incumbent
    world = _public_world(view)
    if world is None:
        return incumbent
    hands, bank = world
    try:
        race = _PublicRace(view)
        if any(available < lower for available, lower in zip(bank, race.initial.bank_lower)):
            return incumbent
        forecasts = _rival_forecasts(view, hands, holding_time=holding_time)
    except _PublicContract:
        return incumbent
    plays = {
        action: _payoff(race, forecasts, hands, bank, RESOURCES.index(action.resource))
        for action in view.legal_actions
        if action.kind == _MONOPOLY and action.resource in RESOURCES
    }
    if incumbent not in plays:
        return incumbent
    best_risk = min(row.risk for row in plays.values())

    def rank(action: Action):
        score = plays[action]
        return (
            score.points >= race.target,
            score.risk < best_risk + _RISK_MARGIN,
            score.build_value,
            score.haul,
            action is incumbent,
        )

    selected = max(plays, key=rank)
    best = plays[selected]
    if (
        max(view.own_victory_points, *(p.victory_points for p in race.rivals))
        <= race.target - _EARLY_POINT_GAP
        and best.haul < _MINIMUM_HAUL
    ):
        hold = _payoff(race, forecasts, hands, bank, None)
        if hold.build_value >= best.build_value and hold.risk < _RISK_MARGIN:
            remaining = tuple(action for action in view.legal_actions if action.kind != _MONOPOLY)
            return ordinary(replace(view, legal_actions=remaining))
    return selected
