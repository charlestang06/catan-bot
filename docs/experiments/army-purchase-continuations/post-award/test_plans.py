from types import SimpleNamespace

from plans import CITY, BuildPlan, funding_trade, gap

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Action


def test_port_exchange_keeps_the_city_recipe_in_hand():
    cost = PUBLIC_BUILD_COSTS[CITY]
    wood_for_ore = Action("MARITIME_TRADE", give=(2, 0, 0, 0, 0), receive=(0, 0, 0, 0, 1))
    wheat_for_ore = Action("MARITIME_TRADE", give=(0, 0, 0, 2, 0), receive=(0, 0, 0, 0, 1))
    rates = (2, 4, 4, 2, 4)
    view = SimpleNamespace(hand=(2, 0, 0, 2, 2), legal_actions=(wheat_for_ore, wood_for_ore))
    assert gap(view.hand, cost, rates) == 0
    assert funding_trade(view, cost, rates) is wood_for_ore
    view.hand = (0, 0, 0, 2, 2)
    assert gap(view.hand, cost, rates) == 1
    assert funding_trade(view, cost, rates) is None


def test_complete_and_expired_plans_return_the_original_legal_object():
    stock = Action("END_TURN")
    targets = {"city": 19, "site": 28, "edge": None}
    assert BuildPlan("stock", targets, 70).act(None, None, stock) is stock
    plan = BuildPlan("city", targets, 70)
    assert plan.act(None, SimpleNamespace(context=SimpleNamespace(turn_number=79)), stock) is stock
    assert plan.closed
