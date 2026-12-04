from dataclasses import replace

from test_dynamic_trade_policy import EMPTY, TWO_ORE, city_position

from colonist_rl.contracts import RESOURCES, Action
from colonist_rl.dynamic_market import TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.incoming_trade_risk import hand_after_trade
from colonist_rl.planner.v10_pressure import PressureMarketPolicy


class Stock:
    winning = False

    def act(self, view):
        return view.legal_actions[0]

    def _safe(self, view):
        return self.winning


def monopoly_menu():
    # The buyer holds two wood and one ore; the seller's existing ore is enough for
    # its own city once Monopoly collects the buyer's ore plus the payment.
    view = city_position(((1, 0, 0, 2, 2), (2, 0, 0, 0, 1), EMPTY, EMPTY))
    plays = tuple(Action("PLAY_MONOPOLY", resource=r) for r in RESOURCES)
    return replace(view, legal_actions=(Action("END_TURN"), *plays), development=(0, 0, 1, 0, 0))


def test_sale_then_monopoly_returns_the_payment_and_releases_the_extra_purchase():
    view = monopoly_menu()
    policy = PressureMarketPolicy(Stock())
    q = policy.propose_quote(view, TurnHistory(3))
    assert q.give == TWO_ORE and q.receive == (2, 0, 0, 0, 0) and q.audience == (1,)
    paid = replace(view, hand=hand_after_trade(view.hand, q.give, q.receive))
    assert policy.propose_quote(paid, TurnHistory(2)) is None
    play = policy.act(paid)
    assert play.kind == "PLAY_MONOPOLY" and play.resource == "ORE"
    assert policy.act(paid).kind == "END_TURN"
    assert policy.research_changes["monopoly_sale_then_reclaim"] == 1


def test_refused_sale_does_not_force_the_reclaim_or_repeat_a_declined_price():
    view = monopoly_menu()
    policy = PressureMarketPolicy(Stock())
    q = policy.propose_quote(view, TurnHistory(3))
    assert policy.act(view).kind == "END_TURN"
    declined = frozenset((seat, q.give, q.receive) for seat in q.audience)
    second = policy.propose_quote(view, TurnHistory(2, declined, attempted=declined))
    assert second != q


def test_delegates_other_turns_and_preserves_certain_wins():
    view = monopoly_menu()
    policy = PressureMarketPolicy(Stock())
    no_card = replace(view, legal_actions=(Action("END_TURN"),))
    h = TurnHistory(3)
    assert policy.propose_quote(no_card, h) == DynamicTradePolicy(Stock()).propose_quote(no_card, h)
    q = policy.propose_quote(view, h)
    paid = replace(view, hand=hand_after_trade(view.hand, q.give, q.receive))
    other_turn = replace(
        paid, context=replace(paid.context, turn_number=paid.context.turn_number + 4)
    )
    assert policy.act(other_turn).kind == "END_TURN"
    policy.stock.winning = True
    assert policy.act(paid).kind == "END_TURN"
    assert policy.propose_quote(view, h) is None
