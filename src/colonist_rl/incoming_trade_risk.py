"""Value the immediate building opportunities an incoming offer gives either player."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from .consequences import PUBLIC_BUILD_COSTS
from .contracts import ZERO, Action, Observation, ResourceVector
from .public_turn_planner import PublicTurnPlannerPolicy
from .race_to_ten import _trail_length
from .settlement_sites import connectable_road_edges, connected_settlement_sites
from .trades import validate_trade_offer

_SAMPLES = 96


@dataclass(frozen=True)
class IncomingRisk:
    """Shares of the sampled public hand range, rather than calibrated probabilities."""

    hands: int
    new_point_share: float
    new_win_share: float
    own_gain: int


def _bounded_hands(lower, upper, count):
    """Take evenly spaced ranks from bounded integer compositions."""
    if any(lo > hi for lo, hi in zip(lower, upper, strict=True)):
        return ()

    @cache
    def ways(index, remaining):
        if index == len(lower):
            return int(remaining == 0)
        return sum(
            ways(index + 1, remaining - n)
            for n in range(lower[index], min(upper[index], remaining) + 1)
        )

    n = ways(0, count)
    if not n:
        return ()
    samples = min(n, _SAMPLES)
    result = []
    for sample in range(samples):
        rank = (2 * sample + 1) * n // (2 * samples)
        hand, remaining = [], count
        for index, (lo, hi) in enumerate(zip(lower, upper, strict=True)):
            for cards in range(lo, min(hi, remaining) + 1):
                size = ways(index + 1, remaining - cards)
                if rank < size:
                    hand.append(cards)
                    remaining -= cards
                    break
                rank -= size
        result.append(tuple(hand))
    return tuple(result)


def possible_trade_hands(view: Observation, seat: int, required: ResourceVector = ZERO):
    """Sample public-compatible hands, optionally conditioning on disclosed cards."""
    players = {player.player_id: player for player in view.players}
    beliefs = {belief.player_id: belief for belief in view.beliefs}
    belief = beliefs.get(seat)
    other_floor = tuple(
        sum(b.lower[i] for p, b in beliefs.items() if p != seat and p != view.player_id)
        for i in range(5)
    )
    lower = tuple(max(belief.lower[i] if belief else 0, g) for i, g in enumerate(required))
    upper = tuple(
        min(supply - view.hand[i] - other_floor[i], belief.upper[i] if belief else supply)
        for i, supply in enumerate(view.rules.bank_resources)
    )
    return _bounded_hands(lower, upper, players[seat].resource_count)


def point_build_options(view: Observation, seat: int):
    """A bounded set of vacant and connected one-build point opportunities."""
    player = next(p for p in view.players if p.player_id == seat)
    incumbents = [p.player_id for p in view.players if p.has_longest_road]
    incumbent = incumbents[0] if incumbents else None
    rivals = [p for p in view.players if p.player_id != seat]
    own_edges = tuple(view.board.edges[road.edge] for road in view.roads if road.owner == seat)
    enemy_nodes = frozenset(b.vertex for b in view.buildings if b.owner != seat)
    other_max = max(p.longest_road for p in rivals)
    result = []
    if player.cities_left and any(b.owner == seat and b.level == 1 for b in view.buildings):
        result.append((PUBLIC_BUILD_COSTS["BUILD_CITY"], 1))
    sites = (
        connected_settlement_sites(view.board, view.buildings, view.roads, seat)
        if player.settlements_left
        else ()
    )
    if sites:
        swing = 0
        if incumbent != seat and player.longest_road >= 5:
            for vertex in sites:
                lengths = []
                for rival in rivals:
                    edges = tuple(
                        view.board.edges[r.edge] for r in view.roads if r.owner == rival.player_id
                    )
                    if sum(vertex in edge for edge in edges) < 2:
                        lengths.append(rival.longest_road)
                        continue
                    blockers = frozenset(
                        b.vertex for b in view.buildings if b.owner != rival.player_id
                    )
                    lengths.append(_trail_length(edges, blockers | {vertex}))
                if player.longest_road > max(lengths):
                    swing = 2
                    break
        result.append((PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], 1 + swing))
    if (
        incumbent != seat
        and player.roads_left
        and len(own_edges) + 1 > other_max
        and len(own_edges) + 1 >= 5
        and any(
            _trail_length((*own_edges, view.board.edges[index]), enemy_nodes)
            >= max(5, other_max + 1)
            for index in connectable_road_edges(view.board, view.buildings, view.roads, seat)
        )
    ):
        result.append((PUBLIC_BUILD_COSTS["BUILD_ROAD"], 2))
    return tuple(result)


def affordable_build_points(hand, options):
    return max(
        (gain for cost, gain in options if all(n >= k for n, k in zip(hand, cost, strict=True))),
        default=0,
    )


def hand_after_trade(
    hand: ResourceVector, give: ResourceVector, receive: ResourceVector
) -> ResourceVector:
    return tuple(h - g + r for h, g, r in zip(hand, give, receive, strict=True))


def protect_against_winning_trade(view: Observation, action: Action) -> Action:
    """Decline if the exchange makes a one-build win certain from public cards."""
    offer = view.context.offer
    if (
        action.kind != "ACCEPT_TRADE"
        or view.context.kind != "TRADE_RESPONSE"
        or offer is None
        or not validate_trade_offer(offer, view, view.context)
    ):
        return action
    proposer = next(p for p in view.players if p.player_id == offer.proposer)
    needed = view.rules.victory_points - proposer.victory_points
    if not 1 <= needed <= 3:  # A settlement that also takes Longest Road can score three.
        return action

    # The offer itself discloses cards. Combine it with public bounds and the
    # total hand size, without assuming a distribution for the unknown cards.
    count = proposer.resource_count
    belief = next((b for b in view.beliefs if b.player_id == proposer.player_id), None)
    lower = tuple(map(max, offer.give, belief.lower)) if belief else offer.give
    upper = belief.upper if belief else (count,) * len(lower)
    upper_total = sum(upper)
    if sum(lower) > count or upper_total < count or any(lo > hi for lo, hi in zip(lower, upper)):
        return action
    lower = tuple(max(lo, count - (upper_total - hi)) for lo, hi in zip(lower, upper))
    after = hand_after_trade(lower, offer.give, offer.receive)
    options = point_build_options(view, proposer.player_id)
    # Even if an unknown card might already fund a win, don't make it certain.
    before_points = affordable_build_points(lower, options)
    after_points = affordable_build_points(after, options)
    if not before_points < needed <= after_points:
        return action
    return next(
        (
            a
            for a in view.legal_actions
            if a.kind == "REJECT_TRADE" and a.offer_id == offer.offer_id
        ),
        action,
    )


def assess_incoming(view: Observation) -> IncomingRisk:
    """Compare one-build availability on both sides using only the recipient's view."""
    offer = view.context.offer
    if (
        offer is None
        or view.context.kind != "TRADE_RESPONSE"
        or not validate_trade_offer(offer, view, view.context)
    ):
        return IncomingRisk(0, 0, 0, 0)
    own_options = point_build_options(view, view.player_id)
    own_after = hand_after_trade(view.hand, offer.receive, offer.give)
    own_gain = affordable_build_points(own_after, own_options) - affordable_build_points(
        view.hand, own_options
    )
    proposer = next(p for p in view.players if p.player_id == offer.proposer)
    possibilities = possible_trade_hands(view, offer.proposer, offer.give)
    options = point_build_options(view, offer.proposer)
    new_points = new_wins = 0
    points_to_win = view.rules.victory_points - proposer.victory_points
    for hand in possibilities:
        before = affordable_build_points(hand, options)
        after = affordable_build_points(hand_after_trade(hand, offer.give, offer.receive), options)
        new_points += after > before
        new_wins += before < points_to_win <= after
    size = len(possibilities)
    return IncomingRisk(
        size, new_points / size if size else 0, new_wins / size if size else 0, own_gain
    )


class IncomingTradeRiskPolicy:
    """An offer response overlay with a same-parent score-only control."""

    def __init__(self, parent=None, *, response="risk"):
        if response not in ("raw", "score", "risk"):
            raise ValueError("unknown incoming trade policy")
        self.parent = PublicTurnPlannerPolicy() if parent is None else parent
        self.response = response

    def respond(self, view: Observation, baseline: Action, assessment: IncomingRisk | None = None):
        if (
            self.response == "raw"
            or view.context.kind != "TRADE_RESPONSE"
            or view.context.offer is None
            or baseline.kind != "ACCEPT_TRADE"
        ):
            return baseline
        proposer = next(p for p in view.players if p.player_id == view.context.offer.proposer)
        target = view.rules.victory_points
        if self.response == "score":
            veto = proposer.victory_points >= target - 2
        elif proposer.victory_points >= target - 3:
            risk = assess_incoming(view) if assessment is None else assessment
            leads = proposer.victory_points == max(p.victory_points for p in view.players)
            veto = risk.new_win_share >= 0.25 or (
                leads and risk.new_point_share >= 0.4 and risk.own_gain <= 0
            )
        else:
            veto = False
        if veto:
            offer_id = view.context.offer.offer_id
            return next(
                (
                    a
                    for a in view.legal_actions
                    if a.kind == "REJECT_TRADE" and a.offer_id == offer_id
                ),
                baseline,
            )
        return baseline

    def act(self, view: Observation) -> Action:
        return self.respond(view, self.parent.act(view))
