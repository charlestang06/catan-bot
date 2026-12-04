"""Price the cost of waiting one round before trading for an opening settlement."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..contracts import RESOURCES, Observation, TradeOffer
from ..incoming_trade_risk import hand_after_trade, possible_trade_hands
from ..settlement_sites import settlement_exclusion, settlement_site_distances
from .goal_trade import _CITY, _DEVELOPMENT, _ROAD, _SETTLEMENT, _UNIT_CARDS, can_propose_goal_trade
from .learned_trade import _recipient_can_trade
from .road_plan_value import ROLLS, board_production, maritime_ratios
from .waiting_cost import _production, _rival_deadlines

_BUNDLE = tuple(r + s for r, s in zip(_ROAD, _SETTLEMENT, strict=True))


@dataclass(frozen=True)
class OpeningUrgencyDecision:
    target: int
    roads: int
    status: str
    stock_offer: TradeOffer | None
    offer: TradeOffer | None
    rival_denial_share: float
    next_round_site_cards: float
    extra_port_conversions: float
    project_funding_gain: float
    alternative: str
    alternative_loss: float
    recipient_gain: float

    @property
    def changed(self) -> bool:
        return self.offer != self.stock_offer


def _fundable(hands, cost, rates, bank):
    balance = np.asarray(hands) - cost
    missing = np.maximum(-balance, 0)
    return (missing <= bank).all(axis=-1) & (
        (np.maximum(balance, 0) // rates).sum(axis=-1) >= missing.sum(axis=-1)
    )


def _recipient_gain(view, offer, board, costs):
    hands = possible_trade_hands(view, offer.recipient)
    if not hands:
        return None
    held = np.asarray(hands)
    able = (held >= offer.receive).all(axis=1)
    if not able.any() or not _recipient_can_trade(view, offer):
        return None
    held = held[able]
    after = held + offer.give - np.asarray(offer.receive)
    rates = maritime_ratios(
        board.ports, (b.vertex for b in view.buildings if b.owner == offer.recipient)
    )
    bank = view.rules.bank_resources if view.bank is None else view.bank
    # Give preference to partners who can supply the card without newly funding
    # a city, a development card, or a reachable expansion of their own.
    gains = np.zeros(len(held), dtype=bool)
    for cost in costs:
        gains |= _fundable(after, cost, rates, bank) & ~_fundable(held, cost, rates, bank)
    return float(gains.mean()), float(able.mean())


class OpeningUrgency:
    def __init__(self):
        self.turns: set[int] = set()

    def observe_turn(self, view: Observation) -> None:
        ctx = view.context
        if (
            len(self.turns) <= 5
            and ctx.turn_number <= 25
            and ctx.kind in ("TURN", "PLAY_TURN")
            and ctx.actor == ctx.turn_owner == view.player_id
        ):
            self.turns.add(ctx.turn_number)

    def choose(self, view: Observation, stock: TradeOffer | None, prior_target: int | None):
        self.observe_turn(view)
        if (
            view.context.turn_number > 25
            or len(self.turns) > 5
            or len(view.players) != 4
            or not can_propose_goal_trade(view)
            or view.own_victory_points > 4
        ):
            return None
        homes = [b.vertex for b in view.buildings if b.owner == view.player_id]
        if len(homes) != 2 or any(
            b.level != 1 for b in view.buildings if b.owner == view.player_id
        ):
            return None
        blocked = settlement_exclusion(view.board, view.buildings)
        sites = settlement_site_distances(view, view.player_id, blocked)
        if not sites:
            return None
        roads = min(sites.values())
        cost = np.asarray(_BUNDLE if roads else _SETTLEMENT)
        hand = np.asarray(view.hand)
        board = board_production(view.board)
        bank = view.rules.bank_resources if view.bank is None else view.bank
        rates = maritime_ratios(board.ports, homes)
        if _fundable(hand, cost, rates, bank):
            return None
        after = (
            np.asarray(hand_after_trade(view.hand, stock.give, stock.receive)) if stock else hand
        )
        # Preserve a stock trade that already funds the whole project or a city.
        if stock and (_fundable(after, cost, rates, bank) or _fundable(after, _CITY, rates, bank)):
            return None
        missing = np.maximum(cost - hand, 0)
        seek = missing.sum() == 1 and (hand > cost).any()
        road_offer = bool(
            roads
            and stock
            and any(n and r for n, r in zip(stock.receive, _ROAD, strict=True))
            and not _fundable(hand, _ROAD, rates, bank)
            and _fundable(after, _ROAD, rates, bank)
        )
        if not seek and not road_offer:
            return None

        # Fixed public dice paths, shared by keeping the hand and every offer.
        # This is a one-round affordability comparison; rivals roll in seat order.
        candidates = [s for s, distance in sites.items() if distance == roads]
        production = _production(view, candidates[0])[0][0]
        income = production[view.player_id][ROLLS[:, :4]].sum(axis=1)
        remaining = np.maximum(hand + income - cost, 0)
        old_credits = (remaining // rates).sum(axis=1)
        tile = view.board.tiles[view.robber_tile]

        def site_value(site):
            pips = int(board.pips[site].sum())
            if tile.number and site in view.board.tile_vertices[view.robber_tile]:
                pips -= 6 - abs(7 - tile.number)
            new_rates = maritime_ratios(board.ports, (*homes, site))
            credits = float(((remaining // new_rates).sum(axis=1) - old_credits).mean())
            return pips / 9, credits  # four expected rolls before our next opportunity

        values = {site: site_value(site) for site in candidates}
        target = (
            prior_target
            if prior_target in values
            else max(candidates, key=lambda s: (sum(values[s]), -s))
        )
        site_cards, port = values[target]
        deadlines = _rival_deadlines(view, target, production, board)
        risk = sum(d < 4 for d in deadlines) / len(deadlines)
        project_before = _fundable(hand + income, cost, rates, bank)
        city_before = _fundable(hand + income, _CITY, rates, bank)
        card_before = _fundable(hand + income, _DEVELOPMENT, rates, bank)

        def price(other, *, settle_now=False):
            # Compare the ability to pay EACH complete recipe by next turn.
            # Score the forgone opportunity against financing the named project.
            gain = float(
                _fundable(other + income, cost, rates, bank).mean() - project_before.mean()
            )
            future = other + income
            future_rates = rates
            if settle_now:
                site_income = board.by_site_and_roll[target].copy()
                if tile.number and target in view.board.tile_vertices[view.robber_tile]:
                    site_income[tile.number, RESOURCES.index(tile.resource)] -= 1
                future = future - cost + site_income[ROLLS[:, :4]].sum(axis=1)
                future_rates = maritime_ratios(board.ports, (*homes, target))
            alternatives = []
            for before, recipe, name in (
                (city_before, _CITY, "city"),
                (card_before, _DEVELOPMENT, "development"),
            ):
                outside = before.mean()
                if settle_now and stock is not None:
                    outside = max(outside, _fundable(after + income, recipe, rates, bank).mean())
                alternatives.append(
                    (float(outside - _fundable(future, recipe, future_rates, bank).mean()), name)
                )
            loss, alternative = max(alternatives)
            return gain, alternative, max(0.0, loss)

        def decision(status, offer, gain, alternative, loss, recipient=0.0):
            return OpeningUrgencyDecision(
                target,
                roads,
                status,
                stock,
                offer,
                risk,
                site_cards,
                port,
                gain,
                alternative,
                loss,
                recipient,
            )

        # Value a new settlement at its point plus the coming round's incremental
        # cards / conversions in units of a four-card settlement bill.
        site_weight = 1 + (site_cards + port) / sum(_SETTLEMENT)
        if seek and risk >= 0.25:
            want = _UNIT_CARDS[int(np.argmax(missing))]
            best = None
            for i in np.flatnonzero(hand > cost):
                give = _UNIT_CARDS[i]
                paid = hand - give + np.asarray(want)
                gain, alternative, loss = price(paid, settle_now=True)
                for seat in view.context.eligible_partners:
                    rival_sites = settlement_site_distances(view, seat, blocked)
                    rival_costs = [_CITY, _DEVELOPMENT]
                    if rival_sites:
                        rival_costs.append(_BUNDLE if min(rival_sites.values()) else _SETTLEMENT)
                    offer = TradeOffer(
                        f"urgency-{view.player_id}-{view.context.version}",
                        view.player_id,
                        seat,
                        give,
                        want,
                    )
                    partner = _recipient_gain(view, offer, board, rival_costs)
                    if partner is None:
                        continue
                    enabled, availability = partner
                    margin = risk * site_weight - loss - enabled
                    if margin <= 0:
                        continue
                    rank = (
                        margin,
                        availability,
                        float(income[:, i].mean()),
                        -((seat - view.player_id) % 4),
                    )
                    if best is None or rank > best[0]:
                        best = (
                            rank,
                            decision(
                                "fund-contested-site", offer, gain, alternative, loss, enabled
                            ),
                        )
            if best is not None:
                return best[1]

        gain, alternative, loss = price(after)
        if road_offer and loss > (max(0.0, gain) + risk) * site_weight:
            return decision("hold-for-alternative", None, gain, alternative, loss)
        return decision("keep-stock", stock, gain, alternative, loss)
