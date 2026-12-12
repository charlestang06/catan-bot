from dataclasses import replace

import pytest

from catan_bot.board import BoardSpec, Port, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
)
from catan_bot.v13_1.play import choose_play, urgent_road, urgent_settlement

_PASS = Action("END_TURN")
_DEV = Action("BUY_DEVELOPMENT_CARD")
_ROAD = Action("BUILD_ROAD", 1)
_SITE = Action("BUILD_SETTLEMENT", 2)
_CITY = Action("BUILD_CITY", 0)


def _view(*actions, hand=(2, 2, 1, 1, 0), vp=4):
    board = BoardSpec.from_hexes([(0, 0)], ["WHEAT"], [8])
    return Observation(
        0, board, RulesConfig.standard(), DecisionContext("PLAY_TURN", 0, 0, 5, has_rolled=True),
        tuple(PublicPlayer(i, vp, n, 0) for i, n in enumerate((sum(hand), 4, 0, 0))),
        hand, ZERO, (Building(0, 0), Building(4, 1)), (Road(0, 0), Road(2, 1)), -1,
        (*actions, _PASS),
    )


def test_contested_road_then_replan_at_destination():
    view = _view(_ROAD)
    assert urgent_road(view) == _ROAD
    assert choose_play(view, _PASS) == _ROAD
    after = replace(view, roads=(*view.roads, Road(1, 0)), legal_actions=(_SITE, _PASS))
    assert choose_play(after, _PASS) == _SITE
    assert urgent_road(replace(view, hand=(1, 2, 1, 1, 0))) is None
    assert urgent_road(replace(view, roads=(Road(0, 0),))) is None
    assert urgent_road(replace(view, legal_actions=(_ROAD, _CITY, _PASS))) is None
    assert urgent_road(replace(view, context=replace(view.context, free_roads=1))) is None


def test_blocked_spur_replans_to_city_then_dev_without_reusing_target():
    view = _view(_ROAD, _CITY, _DEV, hand=(1, 1, 1, 2, 3))
    blocked = replace(view, buildings=(*view.buildings, Building(2, 1)))
    assert choose_play(blocked, _ROAD) == _CITY
    assert choose_play(replace(blocked, legal_actions=(_ROAD, _DEV, _PASS)), _ROAD) == _DEV
    assert choose_play(view, _ROAD) == _ROAD
    leader = replace(blocked.players[0], longest_road=4)
    assert choose_play(replace(blocked, players=(leader, *blocked.players[1:])), _ROAD) == _ROAD


@pytest.mark.parametrize(
    "hand,vp,number,expected",
    [
        ((2, 4, 2, 2, 2), 4, 8, _DEV),  # steal8322 v223, both purchases fit
        ((2, 4, 1, 1, 1), 4, 8, _SITE),  # v224, only one purchase fits
        ((1, 1, 2, 1, 1), 8, 2, _SITE),  # fort6648 v430, two points from victory
        ((1, 1, 2, 1, 1), 4, 2, _DEV),
    ],
)
def test_direct_point_before_spending_its_last_grain(hand, vp, number, expected):
    view = _view(_SITE, _DEV, hand=hand, vp=vp)
    board = BoardSpec.from_hexes([(0, 0)], ["WHEAT"], [number])
    view = replace(view, board=board, roads=(Road(0, 0), Road(1, 0)))
    assert choose_play(view, _DEV) == expected


def test_non_turn_and_trade_that_still_funds_settlement_keep_native():
    bank = Action("MARITIME_TRADE", give=(0, 0, 0, 3, 0), receive=(0, 0, 0, 0, 1))
    view = _view(_SITE, bank, hand=(1, 1, 2, 4, 0), vp=8)
    assert choose_play(view, bank) == bank
    reply = replace(view, context=replace(view.context, kind="TRADE_RESPONSE"))
    assert choose_play(reply, _PASS) == _PASS
    assert choose_play(replace(view, development=(0, 0, 0, 0, 1)), bank) == _SITE


def test_only_approach_at_risk_reserves_one_road_while_one_card_short():
    # Rival road reaches vertex 2. Two cards may suffice to take edge 1.
    view = _view(_ROAD, hand=(2, 1, 1, 1, 0))
    view = replace(
        view,
        board=replace(view.board, ports=(Port((2, 3), "WHEAT", 2),)),
        players=(view.players[0], replace(view.players[1], resource_count=2), *view.players[2:]),
    )
    assert urgent_road(view) is None  # Try to trade for the missing brick first.
    assert choose_play(view, _PASS) == _ROAD
    assert urgent_road(replace(view, hand=(2, 2, 1, 1, 0))) == _ROAD
    assert choose_play(replace(view, hand=(1, 1, 1, 1, 0)), _PASS) == _PASS
    assert choose_play(replace(view, roads=(Road(0, 0),)), _PASS) == _PASS
    after = replace(view, roads=(*view.roads, Road(1, 0)), legal_actions=(Action("BUILD_ROAD", 5), _PASS))
    assert choose_play(after, _PASS) == _PASS


def test_funded_race_finishes_before_another_invitation_or_road():
    view = _view(_SITE, Action("BUILD_ROAD", 5), hand=(2, 2, 1, 1, 0))
    view = replace(view, roads=(*view.roads, Road(1, 0)))
    assert urgent_settlement(view) == _SITE
    assert choose_play(view, view.legal_actions[1]) == _SITE
    assert urgent_settlement(replace(view, roads=(Road(0, 0), Road(1, 0)))) is None


def test_exclusive_approach_finishes_at_high_value_shared_tip():
    # Same 2-card rival and port as the approach test, now after paying for the road.
    base = _view(_SITE, Action("BUILD_ROAD", 5), hand=(1, 1, 1, 1, 0))
    rival = replace(base.players[1], resource_count=2)
    view = replace(
        base,
        board=replace(base.board, ports=(Port((2, 3), "WHEAT", 2),)),
        roads=(*base.roads, Road(1, 0)),
        players=(base.players[0], rival, *base.players[2:]),
    )
    assert urgent_settlement(view) == _SITE
    assert choose_play(view, view.legal_actions[1]) == _SITE
    assert urgent_settlement(replace(view, board=base.board)) is None
    assert urgent_settlement(replace(view, roads=(Road(0, 0), Road(1, 0)))) is None
    assert urgent_settlement(replace(view, legal_actions=(*view.legal_actions, _CITY))) is None
    assert urgent_settlement(replace(view, legal_actions=(*view.legal_actions, Action("BUILD_SETTLEMENT", 5)))) is None
    for weak in (replace(rival, resource_count=1), replace(rival, settlements_left=0)):
        assert urgent_settlement(replace(view, players=(base.players[0], weak, *base.players[2:]))) is None
