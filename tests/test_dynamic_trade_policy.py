from dataclasses import replace

import numpy as np

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    TradeOffer,
)
from colonist_rl.dynamic_market import Quote, TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy, _prices_for_goals
from colonist_rl.planner.policy import PlannerPolicy

WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)
TWO_ORE = (0, 0, 0, 0, 2)
EMPTY = (0, 0, 0, 0, 0)
CITY = (0, 0, 0, 2, 3)


def city_position(hands, *, points=(3, 3, 3, 3)):
    # Only the city is physically available to the buyer. Public information
    # accounts for the deck and the recipients' holdings.
    return Observation(
        player_id=0,
        board=BoardSpec.standard(7),
        rules=RulesConfig.standard(),
        context=DecisionContext(
            "PLAY_TURN", 0, 0, 24, 12, has_rolled=True, eligible_partners=(1, 2, 3)
        ),
        players=tuple(
            PublicPlayer(
                i,
                points[i],
                sum(h),
                (0, 7, 7, 7)[i],
                roads_left=0,
                settlements_left=0,
                cities_left=3,
            )
            for i, h in enumerate(hands)
        ),
        hand=hands[0],
        development=EMPTY,
        buildings=(Building(0, 0),),
        roads=(),
        robber_tile=0,
        legal_actions=(Action("END_TURN"),),
        beliefs=tuple(ResourceBelief(i, h, h, h, EMPTY, True) for i, h in enumerate(hands) if i),
    )


def test_bundled_shortfall_is_a_real_offer_and_payment_reserves_the_city():
    view = city_position(((1, 1, 0, 2, 1), TWO_ORE, TWO_ORE, TWO_ORE))
    policy = DynamicTradePolicy(PlannerPolicy())
    history = TurnHistory(remaining=1)
    # A fresh two-card request is still possible after every single-card price was refused.
    rejected = frozenset(
        (seat, p.give, p.receive)
        for p in _prices_for_goals(view.hand, (CITY,))
        for seat in (1, 2, 3)
        if p.receive == ORE
    )
    quote = policy.propose_quote(view, replace(history, declined=rejected))
    assert quote is not None and quote.receive == TWO_ORE
    assert len(quote.audience) >= 2
    assert (np.array(view.hand) - quote.give + quote.receive >= CITY).all()
    live = Quote(
        "q1",
        view.context.version,
        view.context.turn_number,
        0,
        quote.audience,
        quote.give,
        quote.receive,
    )
    assert policy.choose_partner(view, live, reversed(quote.audience)) == quote.audience[0]
    assert policy.choose_partner(view, live, ()) is None
    stale = replace(view, context=replace(view.context, version=view.context.version + 1))
    assert policy.choose_partner(stale, live, quote.audience) is None


def test_only_possible_supplier_can_be_asked_and_an_inverse_trade_is_suppressed():
    view = city_position(((1, 0, 0, 2, 2), ORE, EMPTY, EMPTY))
    policy = DynamicTradePolicy(PlannerPolicy())
    quote = policy.propose_quote(view, TurnHistory(1))
    assert quote is not None and (quote.audience, quote.give, quote.receive) == ((1,), WOOD, ORE)
    inverse = TradeOffer("earlier", 0, 2, ORE, WOOD)
    assert policy.propose_quote(view, TurnHistory(2, settled=(inverse,))) is None
    assert policy.propose_quote(view, TurnHistory(1, frozenset({(1, WOOD, ORE)}))) is None
    assert policy.propose_quote(view, TurnHistory(0)) is None


def test_proposal_leaves_certified_win_to_the_normal_move_policy():
    view = city_position(((1, 0, 0, 2, 2), ORE, ORE, ORE))

    class ProvenRoute:
        def _safe(self, observation):
            assert observation == view
            return True

    assert DynamicTradePolicy(ProvenRoute()).propose_quote(view, TurnHistory(3)) is None


def test_no_shopping_in_an_opponent_turn_or_a_forced_phase():
    view = city_position(((1, 0, 0, 2, 2), ORE, ORE, ORE))
    policy = DynamicTradePolicy(PlannerPolicy())
    for changes in ({"turn_owner": 1}, {"free_roads": 1}, {"has_rolled": False}):
        assert (
            policy.propose_quote(
                replace(view, context=replace(view.context, **changes)), TurnHistory(3)
            )
            is None
        )


def test_outside_bank_exchange_matches_only_remaining_price():
    view = city_position(((2, 0, 0, 2, 2), ORE, EMPTY, EMPTY))
    bank_trade = Action("MARITIME_TRADE", give=(2, 0, 0, 0, 0), receive=ORE)
    view = replace(view, legal_actions=(*view.legal_actions, bank_trade))
    policy = DynamicTradePolicy(PlannerPolicy())
    history = TurnHistory(remaining=1, declined=frozenset({(1, WOOD, ORE)}))
    assert policy.propose_quote(view, history) is None


def test_seat_whose_city_would_finish_is_excluded_from_invitation():
    view = city_position(
        ((0, 0, 0, 1, 4), (0, 0, 0, 3, 2), (0, 0, 0, 1, 0), EMPTY), points=(3, 9, 3, 3)
    )
    view = replace(view, buildings=(*view.buildings, Building(11, 1)))
    quote = DynamicTradePolicy(PlannerPolicy()).propose_quote(view, TurnHistory(2))
    assert quote is not None
    assert quote.audience == (2,)
    assert quote.give == ORE and quote.receive == (0, 0, 0, 1, 0)


def test_sellers_can_supply_a_city_in_two_separate_deals():
    hands = ((2, 0, 0, 2, 1), ORE, ORE, EMPTY)
    view = city_position(hands)
    policy = DynamicTradePolicy(PlannerPolicy())
    first = policy.propose_quote(view, TurnHistory(2))
    assert first is not None and first.give == WOOD and first.receive == ORE
    assert 1 in first.audience and 2 in first.audience
    after = city_position(((1, 0, 0, 2, 2), WOOD, ORE, EMPTY))
    paid = TradeOffer("first", 0, 1, WOOD, ORE)
    second = policy.propose_quote(after, TurnHistory(1, settled=(paid,)))
    assert second is not None
    assert (second.audience, second.give, second.receive) == ((2,), WOOD, ORE)
    assert (np.asarray(after.hand) - second.give + second.receive >= CITY).all()
