"""Eligibility for domestic trades that complete a build at current public scores."""

from collections.abc import Iterable

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, Observation, ResourceVector, TradeOffer
from ..settlement_sites import connectable_road_edges, connected_settlement_sites
from ..trades import validate_trade_offer


def development_purchase_available(view: Observation) -> bool:
    """Known public stock wins; legacy views require positive public evidence."""
    if view.development_cards_remaining is not None:
        return view.development_cards_remaining > 0
    # Knights remain public after play. Other action cards can disappear from
    # public counts, so allow for their entire initial supply having been used.
    other_actions = sum(
        n
        for kind, n in zip(DEVELOPMENT_CARDS, view.rules.development_cards, strict=True)
        if kind not in ("KNIGHT", "VICTORY_POINT")
    )
    removed_upper_bound = other_actions + sum(
        p.development_count + p.played_knights for p in view.players
    )
    return sum(view.rules.development_cards) > removed_upper_bound or any(
        a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions
    )


def spend_options(view: Observation) -> dict[str, ResourceVector]:
    """Purchases with the required piece, site or publicly established deck stock."""
    actor = view.player_id
    own = next(p for p in view.players if p.player_id == actor)
    dev_stock = development_purchase_available(view)
    available = {
        "BUILD_CITY": own.cities_left
        and any(b.owner == actor and b.level == 1 for b in view.buildings),
        "BUILD_SETTLEMENT": own.settlements_left
        and connected_settlement_sites(view.board, view.buildings, view.roads, actor),
        "BUILD_ROAD": own.roads_left
        and connectable_road_edges(view.board, view.buildings, view.roads, actor),
        "BUY_DEVELOPMENT_CARD": dev_stock,
    }
    return {kind: PUBLIC_BUILD_COSTS[kind] for kind, allowed in available.items() if allowed}


def _partners_at_or_below(view: Observation) -> set[int]:
    own_vp = next(p.victory_points for p in view.players if p.player_id == view.player_id)
    return {
        p.player_id
        for p in view.players
        if p.player_id != view.player_id and p.victory_points <= own_vp
    }


def eligible_trade_partners(view: Observation) -> tuple[int, ...]:
    """Apply the public-score limit to the outgoing partner menu, preserving order."""
    allowed = _partners_at_or_below(view)
    return tuple(seat for seat in view.context.eligible_partners if seat in allowed)


def fills_purchase(
    hand: ResourceVector,
    give: ResourceVector,
    receive: ResourceVector,
    costs: Iterable[ResourceVector],
) -> bool:
    """The incoming cards supply exactly a shortfall, and payment preserves that purchase."""
    if not any(receive):
        return False
    return any(
        all(
            got == max(need - held, 0) and paid <= max(held - need, 0)
            for held, need, paid, got in zip(hand, cost, give, receive, strict=True)
        )
        for cost in costs
    )


def meets_trade_requirements(view: Observation, offer: TradeOffer) -> bool:
    """Check trade legality, both public scores and the value of the exact terms to the actor."""
    if not validate_trade_offer(offer, view, view.context):
        return False
    partner = offer.recipient if offer.proposer == view.player_id else offer.proposer
    if partner not in _partners_at_or_below(view):
        return False
    give, receive = offer.for_player(view.player_id)
    return fills_purchase(view.hand, give, receive, spend_options(view).values())
