"""Rerank a proposed V13 invitation using the active player's public observation.

Use the fraction of invitations with a visible willing seller in 13 ranked
replays as a smoothed relative prior. The data do not measure responses that
disappeared between samples. All utility weights below are heuristics.
"""

from dataclasses import asdict, dataclass
from itertools import combinations_with_replacement

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import ZERO, Observation, ResourceBelief, ResourceVector, TradeOffer
from ..dynamic_market import QuoteRequest, TurnHistory
from ..planner.road_plan_value import board_production
from ..settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
    settlement_site_distances,
)
from ..trades import validate_trade_offer
from .play import _ROAD_AND_SITE, _contested, _values

# (cards paid, cards requested) -> (at least one willing original-price seller, posted)
_WILLING = {(1, 2): (4, 110), (1, 1): (17, 64), (2, 1): (15, 71), (2, 2): (13, 120)}
_POINTS = ("BUILD_CITY", "BUILD_SETTLEMENT")
_VALUE = {
    "BUILD_CITY": 5.0,
    "BUILD_SETTLEMENT": 4.0,
    "BUY_DEVELOPMENT_CARD": 1.8,
    "BUILD_ROAD": 1.0,
}


def _goals(view, player):
    seat = player.player_id
    if player.cities_left and any(b.owner == seat and b.level == 1 for b in view.buildings):
        yield "BUILD_CITY"
    if player.settlements_left and connected_settlement_sites(
        view.board, view.buildings, view.roads, seat
    ):
        yield "BUILD_SETTLEMENT"
    if view.development_cards_remaining != 0:
        yield "BUY_DEVELOPMENT_CARD"
    if player.roads_left and connectable_road_edges(view.board, view.buildings, view.roads, seat):
        yield "BUILD_ROAD"


def _covers(hand, cost):
    return all(h >= n for h, n in zip(hand, cost, strict=True))


def _ready(hand, goals):
    return {goal for goal in goals if _covers(hand, PUBLIC_BUILD_COSTS[goal])}


def _alternatives(view, native, goals):
    """Use the precise shortage of a reachable build and pay from its surplus."""
    yield native
    for goal in goals:
        cost = PUBLIC_BUILD_COSTS[goal]
        missing = tuple(max(c - n, 0) for c, n in zip(cost, view.hand, strict=True))
        if sum(missing) not in (1, 2):
            continue
        # Pursue the proposed resource plan unless a different ask scores
        # a point. A possible road alone is a poor reason to change plans.
        if goal not in _POINTS and not _covers(native.receive, missing):
            continue
        spare = [i for i, n in enumerate(view.hand) if n > cost[i]]
        for size in range(sum(missing), 3):
            for indices in combinations_with_replacement(spare, size):
                pay = tuple(indices.count(i) for i in range(len(cost)))
                if all(view.hand[i] - pay[i] >= cost[i] for i in spare):
                    yield QuoteRequest(native.audience, pay, missing)


def _race_prices(view, history, native, supply):
    """Try an even price only when the full road + site remains in reach."""
    if sum(view.hand) < sum(_ROAD_AND_SITE):
        return {}
    shortage = tuple(max(0, c - n) for n, c in zip(view.hand, _ROAD_AND_SITE, strict=True))
    if (
        not any(shortage)
        or any(shortage[2:])
        or sum(shortage) > min(history.remaining, 2)
        or not _covers(supply, shortage)
    ):
        return {}
    # Preserve a native 1:1 unless a single exchange completes the route.
    if sum(shortage) > 1 and sum(native.give) == sum(native.receive) == 1:
        return {}
    excluded = settlement_exclusion(view.board, view.buildings)
    sites = settlement_site_distances(view, view.player_id, excluded)
    if not sites or 0 in sites.values():
        return {}
    # Use the same threat and neighboring-site rules as the purchase decision.
    contested = sites.keys() & _contested(view, excluded)
    if not contested:
        return {}
    values = _values(view)
    site = max(sorted(contested), key=lambda v: values[v])
    if values[site] < 7:
        return {}
    singles = tuple(tuple(int(i == j) for j in range(5)) for i in range(5))
    return {
        QuoteRequest(native.audience, singles[i], singles[j]): (site, sum(shortage))
        for i, (n, c) in enumerate(zip(view.hand, _ROAD_AND_SITE, strict=True))
        if n > c
        for j, count in enumerate(shortage)
        if count
    }


def _production(view, seat):
    pips = board_production(view.board).pips
    return tuple(
        sum(int(pips[b.vertex, i]) * b.level for b in view.buildings if b.owner == seat)
        for i in range(len(view.hand))
    )


def _floor(player, belief, floors):
    """Keep consistent public lower bounds only, never the sampled hidden hand."""
    known = belief.lower if belief else ZERO
    memory = (floors or {}).get(player.player_id, ZERO)
    combined = tuple(map(max, known, memory))
    if sum(combined) <= player.resource_count and (not belief or _covers(belief.upper, combined)):
        return combined
    return known if sum(known) <= player.resource_count else ZERO


def _public_inventory(view, beliefs, floors):
    """Validate visible evidence against guaranteed stock, never a sampled bank."""
    rivals = [p for p in view.players if p.player_id != view.player_id]
    total = sum(p.resource_count for p in rivals)
    outside = tuple(n - h for n, h in zip(view.rules.bank_resources, view.hand, strict=True))
    guaranteed = tuple(
        max(n - total, bound)
        for n, bound in zip(outside, view.bank_lower_bound or ZERO, strict=True)
    )
    supply = tuple(n - b for n, b in zip(outside, guaranteed, strict=True))
    lower = {p.player_id: _floor(p, beliefs.get(p.player_id), floors) for p in rivals}
    reserved = tuple(map(sum, zip(*lower.values(), strict=True)))
    if not _covers(supply, reserved):
        # Drop inconsistent memory but preserve current observation evidence.
        lower = {p.player_id: _floor(p, beliefs.get(p.player_id), None) for p in rivals}
        reserved = tuple(map(sum, zip(*lower.values(), strict=True)))
        if not _covers(supply, reserved):
            lower = dict.fromkeys(lower, ZERO)
            reserved = ZERO
    return guaranteed, supply, lower, reserved


def _new_builds(lower, give, receive, goals):
    # The seller must already hold what they have agreed to transfer. The
    # other guaranteed cards survive the trade even when the hand is partial.
    before = tuple(map(max, lower, receive))
    after = tuple(h + g - r for h, g, r in zip(before, give, receive, strict=True))
    return _ready(after, goals) - _ready(before, goals)


def gives_rival_win(view, seat, give, receive, *, floors=None):
    """Whether our payment would fund a visible winning point for a rival.

    Both baskets use our perspective. Only visible points and guaranteed
    resources count. No assumption about the rival's hidden development cards.
    """
    players = {p.player_id: p for p in view.players}
    rival = players[seat]
    target = view.rules.victory_points
    if rival.victory_points + 1 < target:
        return False
    if (
        view.context.turn_owner == view.player_id
        and view.own_victory_points + 1 >= target
        and _covers(view.hand, give)
    ):
        after = tuple(h - g + r for h, g, r in zip(view.hand, give, receive, strict=True))
        if _ready(after, _goals(view, players[view.player_id])).intersection(_POINTS):
            return False
    beliefs = {b.player_id: b for b in view.beliefs}
    _, _, holdings, _ = _public_inventory(view, beliefs, floors)
    lower = holdings[seat]
    if sum(map(max, lower, receive)) > rival.resource_count:
        return False
    return bool(_new_builds(lower, give, receive, _goals(view, rival)).intersection(_POINTS))


@dataclass(frozen=True)
class _Seller:
    count: int
    points_left: int
    production: tuple
    goals: tuple
    belief: ResourceBelief | None
    lower: ResourceVector
    available: ResourceVector

    def interest(self, quote):
        """Seller receives our payment. A public need raises interest and risk."""
        if sum(map(max, self.lower, quote.receive)) > self.count:
            return 0.0, False
        if not _covers(self.available, quote.receive):
            return 0.0, False
        if self.belief is not None and not _covers(self.belief.upper, quote.receive):
            return 0.0, False
        newly_ready = _new_builds(self.lower, quote.give, quote.receive, self.goals)
        if newly_ready.intersection(_POINTS) and self.points_left <= 1:
            return 1.6, True
        if self.count == sum(self.lower):
            return (1.6 if newly_ready else 0.75), False

        # Production is only a scarcity proxy. Do not infer a missing card
        # merely because a player has no source of that resource.
        def scarcity(basket):
            return sum(n / (1 + p) for n, p in zip(basket, self.production, strict=True)) / sum(
                basket
            )

        # A possible seller with an unsupported hand is weaker evidence than
        # one who has publicly demonstrated they hold the requested cards.
        support = 1.0 if _covers(self.lower, quote.receive) else 0.65
        return support * (1 + 0.45 * (scarcity(quote.give) - scarcity(quote.receive))), False


def _score(view, quote, native, goals, sellers, urgent, race, guaranteed):
    paid, asked = sum(quote.give), sum(quote.receive)
    if (paid, asked) not in _WILLING:
        return None
    if any(
        not validate_trade_offer(
            TradeOffer("draft", view.player_id, seat, quote.give, quote.receive), view, view.context
        )
        for seat in quote.audience
    ):
        return None
    if any(
        a.kind == "MARITIME_TRADE"
        and _covers(guaranteed, a.receive)
        and _covers(quote.give, a.give)
        and _covers(a.receive, quote.receive)
        for a in view.legal_actions
    ):
        return None
    after = tuple(h - g + r for h, g, r in zip(view.hand, quote.give, quote.receive, strict=True))
    ready = _ready(after, goals)
    before = _ready(view.hand, goals)
    if before.intersection(_POINTS) and not ready.intersection(_POINTS):
        return None
    unlocks = ready - before
    # One-for-two prices settled just twice in 110 observations. Reserve a
    # speculative invitation at that price for a concrete immediate purchase.
    if (paid, asked) == (1, 2) and not unlocks:
        return None
    if quote != native:
        # Avoid spending a ready development card to finance a road, or
        # downgrading the native build to one with less immediate value.
        planned = tuple(
            h - g + r for h, g, r in zip(view.hand, native.give, native.receive, strict=True)
        )
        intended = _ready(planned, goals)
        if race:
            if (before | intended).intersection(_POINTS) or before - ready:
                return None
        elif not unlocks or max(map(_VALUE.get, ready)) < max(
            map(_VALUE.get, before | intended), default=0
        ):
            return None
    wins = (
        bool(ready.intersection(_POINTS))
        and view.own_victory_points + 1 >= view.rules.victory_points
    )
    interests = []
    for seller in sellers:
        interest, enables_win = seller.interest(quote)
        if enables_win and not wins:
            # The buyer filters each willing seller again at checkout. Other
            # seats can still accept the same terms without funding a win.
            interest = 0.0
        elif seller.points_left <= 1 and not wins:
            interest *= 0.25
        elif seller.points_left == 2 and not wins:
            interest *= 0.65
        interests.append(interest)
    if not any(interests):
        return None
    willing, posted = _WILLING[paid, asked]
    prior = (willing + 1) / (posted + 2)
    gain = max((_VALUE[g] for g in unlocks), default=0.0)
    if race:
        gain = max(gain, 4.0 if race[1] == 1 else 2.25)
    if wins:
        gain += 40
    elif urgent and unlocks.intersection(_POINTS):
        gain *= 1.5
    if quote == native:
        gain += 1.0  # Retain native's longer-horizon assessment when evidence is weak.
    gain += 0.55 * (asked - paid)
    return {
        "terms": asdict(quote),
        "unlocks": sorted(unlocks),
        "wins": wins,
        "contested_site": race[0] if race else None,
        "prior": prior,
        "interest": interests,
        "score": gain * prior * sum(interests) / len(interests),
    }


def select_quote(
    view: Observation, history: TurnHistory, native: QuoteRequest | None, *, audit=None, floors=None
) -> QuoteRequest | None:
    """Only refine an existing proposal. Never manufacture a new offer turn."""
    if native is None or not history.remaining or not native.audience or view.context.free_roads:
        return None
    players = {p.player_id: p for p in view.players}
    if len(set(native.audience)) != len(native.audience) or any(
        seat == view.player_id or seat not in view.context.eligible_partners or seat not in players
        for seat in native.audience
    ):
        return None
    own = players[view.player_id]
    goals = tuple(_goals(view, own))
    if view.own_victory_points + 1 >= view.rules.victory_points and any(
        a.kind in _POINTS for a in view.legal_actions
    ):
        return None
    beliefs = {b.player_id: b for b in view.beliefs}
    guaranteed, supply, lower, reserved = _public_inventory(view, beliefs, floors)
    sellers = [
        _Seller(
            players[seat].resource_count,
            view.rules.victory_points - players[seat].victory_points,
            _production(view, seat),
            tuple(_goals(view, players[seat])),
            beliefs.get(seat),
            lower[seat],
            tuple(n - r + h for n, r, h in zip(supply, reserved, lower[seat], strict=True)),
        )
        for seat in native.audience
    ]
    urgent = (
        any(s.points_left <= 2 for s in sellers)
        or view.own_victory_points >= view.rules.victory_points - 2
    )
    ranked = {}
    blocked = history.attempted | history.declined
    races = _race_prices(view, history, native, supply)
    for quote in dict.fromkeys((*_alternatives(view, native, goals), *races)):
        if any((seat, quote.give, quote.receive) in blocked for seat in quote.audience):
            continue
        row = _score(view, quote, native, goals, sellers, urgent, races.get(quote), guaranteed)
        if row is not None:
            ranked[quote] = row
    selected = max(ranked, key=lambda q: (ranked[q]["wins"], ranked[q]["score"]), default=None)
    # A second card can draw a counter or make the difference to a seller.
    # Keep the search price on close calls if it immediately buys a point.
    # Reprice after an unsuccessful attempt in the same position.
    if (
        native in ranked and selected != native and not history.attempted
        and sum(native.give) == 2 and set(ranked[native]["unlocks"]).intersection(_POINTS)
        and ranked[native]["wins"] == ranked[selected]["wins"]
        and ranked[native]["score"] >= 0.8 * ranked[selected]["score"]
    ):
        selected = native
    if audit is not None:
        audit(
            "v13_1_offer",
            {
                "version": view.context.version,
                "native": asdict(native),
                "selected": asdict(selected) if selected else None,
                "urgent": urgent,
                "ranked": sorted(
                    ranked.values(), key=lambda row: (row["wins"], row["score"]), reverse=True
                )[:4],
            },
        )
    return selected
