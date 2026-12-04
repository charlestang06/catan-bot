from dataclasses import replace

from test_dynamic_trade_policy import EMPTY, ORE, TWO_ORE, city_position

from colonist_rl.contracts import Action, Building, TradeOffer
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.v10_trade import V10TradePolicy

BRICK = (0, 1, 0, 0, 0)
DOUBLE_BRICK = (0, 2, 0, 0, 0)
WHEAT = (0, 0, 0, 1, 0)


def test_opening_price_and_refusal_change_the_next_offer_at_the_same_position():
    view = city_position(((0, 2, 0, 2, 2), ORE, EMPTY, EMPTY))
    policy = V10TradePolicy(PlannerPolicy())
    assert policy.propose_quote(view, TurnHistory(3)) == QuoteRequest((1,), BRICK, ORE)
    assert policy.propose_quote(view, TurnHistory(1)) == QuoteRequest((1,), DOUBLE_BRICK, ORE)
    refused = frozenset({(1, BRICK, ORE)})
    assert policy.propose_quote(view, TurnHistory(2, refused, attempted=refused)) == QuoteRequest(
        (1,), DOUBLE_BRICK, ORE
    )
    all_refused = refused | {(1, DOUBLE_BRICK, ORE)}
    assert policy.propose_quote(view, TurnHistory(1, all_refused, attempted=all_refused)) is None


def test_sequence_can_bundle_both_missing_cards_to_complete_purchase():
    hand = (1, 1, 0, 2, 1)
    view = city_position((hand, TWO_ORE, TWO_ORE, TWO_ORE))
    policy = V10TradePolicy(PlannerPolicy())
    request = policy.propose_quote(view, TurnHistory(3))
    assert request == QuoteRequest((1, 2, 3), (1, 1, 0, 0, 0), TWO_ORE)
    assert tuple(h - g + r for h, g, r in zip(hand, request.give, request.receive)) == (
        0,
        0,
        0,
        2,
        3,
    )
    assert policy.research_changes["outgoing_changed"] == 1


def test_proven_finish_delegates_to_the_winning_action():
    class Proven:
        def _safe(self, view):
            return True

    view = city_position(((0, 2, 0, 2, 2), ORE, EMPTY, EMPTY))
    assert V10TradePolicy(Proven()).propose_quote(view, TurnHistory(3)) is None


class RejectIncumbent:
    def act(self, view):
        return next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")


def _seller_position(wood, *, buyer_points=6, bank=None):
    own_hand = (0, 0, 0, 1, 4)
    requester_hand = (wood, 0, 0, 3, 2)
    view = city_position((own_hand, requester_hand, EMPTY, EMPTY), points=(5, buyer_points, 3, 3))
    offer = TradeOffer("offer", 1, 0, WHEAT, ORE)
    return replace(
        view,
        context=replace(view.context, kind="TRADE_RESPONSE", actor=0, turn_owner=1, offer=offer),
        legal_actions=(
            Action("REJECT_TRADE", offer_id="offer"),
            Action("ACCEPT_TRADE", offer_id="offer"),
        ),
        buildings=(Building(0, 0), Building(10, 1)),
        bank=bank,
    )


def test_seller_compares_its_own_new_city_with_proposers_bank_fallback():
    policy = V10TradePolicy(RejectIncumbent())
    assert policy.act(_seller_position(4)).kind == "ACCEPT_TRADE"
    assert policy.act(_seller_position(0)).kind == "REJECT_TRADE"
    assert policy.act(_seller_position(4, bank=(19, 19, 19, 19, 0))).kind == "REJECT_TRADE"
    assert policy.research_changes["seller_rejections_changed"] == 1


def test_immediate_winning_offer_guard_always_overrides_the_outside_option():
    view = _seller_position(4, buyer_points=9)
    assert V10TradePolicy(RejectIncumbent()).act(view).kind == "REJECT_TRADE"
