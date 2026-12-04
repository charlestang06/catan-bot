"""Try a proved three- or four-paid-road Longest Road claim from the present hand."""

from collections import Counter

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.funding import _after_spending
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported
from colonist_rl.planner.race_to_ten import _as_step, _PublicRace
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.settlement_sites import connectable_road_edges

STANDARD = RulesConfig.standard()
MAX_STATES = 2400


def find_claim(view):
    """Breadth first over paid edge sets; sorted legal edge indices break ties."""
    me = view.player_id
    own = view.players[me]
    maximum = min(view.hand[0], view.hand[1], own.roads_left, 4)
    roads = tuple(sorted(r.edge for r in view.roads if r.owner == me))
    required = max(5, max(p.longest_road for p in view.players if p.player_id != me) + 1)
    if maximum < 3 or own.has_longest_road or len(roads) + maximum < required:
        return "insufficient", (), 0
    blockers = tuple(sorted(b.vertex for b in view.buildings if b.owner != me))
    first = sorted(a.target for a in view.legal_actions if a.kind == "BUILD_ROAD")
    frontier = [()]
    seen = set()
    for depth in range(1, maximum + 1):
        upcoming = []
        for path in frontier:
            reachable = (
                first
                if not path
                else connectable_road_edges(
                    view.board, view.buildings, view.roads + tuple(Road(e, me) for e in path), me
                )
            )
            for edge in reachable:
                chain = (*path, edge)
                new = tuple(sorted(chain))
                if new in seen:
                    continue
                if len(seen) >= MAX_STATES:
                    return "budget", (), len(seen)
                seen.add(new)
                if (
                    len(roads) + depth >= required
                    and _trail(view.board, tuple(sorted((*roads, *new))), blockers) >= required
                ):
                    return ("shorter" if depth < 3 else "proved"), chain, len(seen)
                upcoming.append(chain)
        frontier = upcoming
    return "cannot_claim", (), len(seen)


class ClaimPlanner(PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.stats = Counter()
        self.decisions = []
        self.remaining = ()
        self.next_version = None
        self.claim_turn = None
        self.receipts = []

    def act(self, view):
        stock = super().act(view)
        if self.remaining:
            if (
                view.context.turn_number != self.claim_turn
                or view.context.version != self.next_version
                or not _context_supported(view)
            ):
                self.remaining = ()
            else:
                edge = self.remaining[0]
                move = next(
                    (a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge),
                    None,
                )
                if move is not None and (
                    stock is move
                    or (
                        self._finisher.certified_action is not stock
                        and immediate_win_action(view) is None
                        and not stock.kind.startswith("PLAY_")
                    )
                ):
                    self.remaining = self.remaining[1:]
                    self.next_version += 1
                    self.receipts.append([view.context.version, edge])
                    return move
                self.remaining = ()
                self.stats["route_released"] += 1
        if (
            self.decisions
            or view.rules != STANDARD
            or not _context_supported(view)
            or view.own_victory_points < 6
        ):
            return stock
        own = view.players[view.player_id]
        if own.has_longest_road or min(view.hand[0], view.hand[1], own.roads_left) < 3:
            return stock
        self.stats["raw_three_pairs"] += 1
        if (
            immediate_win_action(view) is not None
            or self._finisher.certified_action is stock
            or stock.kind.startswith("PLAY_")
        ):
            self.stats["protect_card_or_win"] += 1
            return stock
        if stock.kind not in {
            "END_TURN",
            "BUILD_ROAD",
            "BUILD_SETTLEMENT",
            "BUILD_CITY",
            "MARITIME_TRADE",
            "BUY_DEVELOPMENT_CARD",
        }:
            return stock
        status, route, nodes = find_claim(view)
        self.stats[status] += 1
        if status != "proved" or (stock.kind == "BUILD_ROAD" and stock.target == route[0]):
            return stock
        race = _PublicRace(view)
        paid = race._play(
            race.initial, race.holder, tuple(PlannedStep("BUILD_ROAD", edge) for edge in route)
        )
        assert paid is not None and paid[1] == view.player_id
        new_points = race.points(*paid)
        assert new_points == view.own_victory_points + 2
        old_points, ceiling = view.own_victory_points, view.own_victory_points
        if stock.kind != "END_TURN":
            after = _after_spending(race, stock)
            if after is None:
                return stock
            state, holder = after
            if self._economy.committed_action is stock and self._economy._remaining:
                committed = race._play(
                    state, holder, tuple(_as_step(a) for a in self._economy._remaining)
                )
                if committed is None:
                    self.stats["unverified_commitment"] += 1
                    return stock
                state, holder = committed
            state, holder, _ = race._turn(state, holder, frozenset())
            old_points = race.points(state, holder)
            if old_points >= new_points or old_points >= view.rules.victory_points:
                self.stats["keep_funded_score"] += 1
                return stock
            if new_points < view.rules.victory_points:
                if any(view.development[:-1]) and not view.context.has_played_development_card:
                    self.stats["protect_unplayed_card"] += 1
                    return stock
                # An upper bound after the ordinary root, before any projected follow-up.
                # Assume every purchase of three cards earns a VP, and allow road ownership.
                initial_after, initial_holder = after
                ceiling = (
                    race.points(initial_after, initial_holder)
                    + (stock.kind == "BUY_DEVELOPMENT_CARD")
                    + sum(initial_after.hand) // 3
                    + 2 * (initial_holder != view.player_id)
                )
                if ceiling >= view.rules.victory_points:
                    self.stats["uncertain_stock_win"] += 1
                    return stock
        self.decisions.append(
            {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "own_points": view.own_victory_points,
                "hand": list(view.hand),
                "stock": [stock.kind, stock.target],
                "route": list(route),
                "stock_funded_score": old_points,
                "claim_score": new_points,
                "stock_upper_if_nonwinning_claim": ceiling
                if new_points < view.rules.victory_points
                else None,
                "examined_states": nodes,
            }
        )
        self.remaining = route[1:]
        self.next_version = view.context.version + 1
        self.claim_turn = view.context.turn_number
        self.stats["fired"] += 1
        self.receipts.append([view.context.version, route[0]])
        return next(
            a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == route[0]
        )
