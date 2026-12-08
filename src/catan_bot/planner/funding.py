"""Fund a scoring route from the public hand, production and bank estimates."""

from dataclasses import replace

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation
from .public_turn_planner import ProjectedTurn, _context_supported, _PublicContract
from .race_to_ten import _DICE_PATHS, _as_intention, _PublicRace

_STANDARD = RulesConfig.standard()
_BUY = "BUY_DEVELOPMENT_CARD"
_COMPARISONS = {_BUY, "BUILD_ROAD", "MARITIME_TRADE", "END_TURN"}


def _after_spending(race: _PublicRace, action: Action) -> tuple[ProjectedTurn, int | None] | None:
    state = race.initial
    if action.kind == _BUY:
        # The card's face is unknown. Project only its cost and the bank deposit.
        cost = PUBLIC_BUILD_COSTS[_BUY]
        return replace(
            state,
            hand=tuple(h - c for h, c in zip(state.hand, cost)),
            bank_lower=tuple(h + c for h, c in zip(state.bank_lower, cost)),
            bank_upper=tuple(h + c for h, c in zip(state.bank_upper, cost)),
        ), race.holder
    if action.kind == "END_TURN":
        return state, race.holder
    root = race._project_root(action)
    return (root.state, root.holder) if root is not None else None


def _funded_rolls(race: _PublicRace, state: ProjectedTurn, holder: int | None) -> int:
    routes = race._routes(
        state.buildings,
        state.roads,
        state.settlements_left,
        state.cities_left,
        state.roads_left,
        frozenset(),
        holder,
    )
    # A reachable rival can claim a contested settlement site before our next turn.
    costs = {
        route.cost
        for route in routes
        if not (
            route.steps[-1].kind == "BUILD_SETTLEMENT" and route.steps[-1].target in race.contested
        )
    }
    forecast = race._forecast_bank(state)
    hits = 0
    for first_roll, *_ in _DICE_PATHS:
        projected = race._roll(forecast, first_roll)
        if any(race._fund(projected, cost) is not None for cost in costs):
            hits += 1
    return hits


class FundingPolicy:
    """Compare the incumbent spend with paying for a point or saving toward one."""

    def __init__(self, parent):
        self.parent = parent
        self._remaining: tuple[Action, ...] = ()
        self._route_turn: int | None = None
        self._last_hold = -100
        self.committed_action: Action | None = None

    def act(self, view: Observation) -> Action:
        self.committed_action = None
        base = self.parent.act(view)
        if (
            view.rules != _STANDARD
            or not _context_supported(view)
            or not 3 <= view.own_victory_points <= 8
        ):
            return base
        turn = view.context.turn_number
        menu = {action: action for action in view.legal_actions}
        if self._remaining and self._route_turn == turn:
            next_action = menu.get(self._remaining[0])
            if next_action is not None:
                self._remaining = self._remaining[1:]
                self.committed_action = next_action
                return next_action
        self._remaining = ()
        if base.kind not in _COMPARISONS:
            return base
        try:
            race = _PublicRace(view)
        except _PublicContract:
            return base
        if base.kind == _BUY and race.own.played_knights >= 2 and not race.own.has_largest_army:
            return base
        spent = _after_spending(race, base)
        if spent is None:
            return base
        after, holder = spent
        state, earned, _ = race._turn(after, holder, frozenset())
        if base.kind != "END_TURN" and race.points(state, earned) > view.own_victory_points:
            self.committed_action = base
            return base

        state, earned, steps = race._turn(race.initial, race.holder, frozenset())
        if steps and race.points(state, earned) > view.own_victory_points:
            route = tuple(map(_as_intention, steps))
            action = menu.get(route[0])
            if action is not None:
                self._route_turn, self._remaining = turn, route[1:]
                self.committed_action = action
                return action
        if (
            base.kind == "END_TURN"
            or sum(view.hand) > view.rules.robber_discard_threshold
            or turn <= self._last_hold + 4
            or max(rival.victory_points for rival in race.rivals) >= 8
        ):
            return base
        save_hits = _funded_rolls(race, race.initial, race.holder)
        if save_hits >= 15 and save_hits - _funded_rolls(race, after, holder) >= 8:
            end = next((a for a in view.legal_actions if a.kind == "END_TURN"), None)
            if end is not None:
                self._last_hold = turn
                self.committed_action = end
                return end
        return base
