from dataclasses import replace
from random import Random

import pytest

from catan_bot.adapters.colonist.open_seat import (
    OpenSeatBoard,
    discard_menu,
    open_seat_state,
    public_hand_sample,
)
from catan_bot.adapters.colonist.v13_live import LiveV13
from catan_bot.adapters.errors import PerceptionError
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, Building, DecisionContext, Observation, PublicPlayer


def _view():
    return Observation(
        player_id=0,
        board=BoardSpec.standard(),
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 1, has_rolled=True),
        players=tuple(PublicPlayer(seat, 0, count, 0) for seat, count in enumerate((2, 1, 1, 0))),
        hand=(1, 0, 1, 0, 0),
        development=ZERO,
        buildings=(),
        roads=(),
        robber_tile=0,
        legal_actions=(Action("END_TURN"),),
        bank=(18, 18, 18, 19, 18),
        development_cards_remaining=25,
    )


def test_open_seat_classic_geometry_and_port_wire_keys():
    view = _view()
    board = OpenSeatBoard(view.board)
    encoded = board.wire(view.robber_tile)
    assert len(encoded["tiles"]) == 37
    assert len({tuple(map(tuple, vertex)) for vertex in board.vertices}) == 54
    assert len(board.paths) == 72
    assert len(encoded["harbors"]) == 9
    for harbor in encoded["harbors"]:
        shared = set(map(tuple, harbor["path"][0])) & set(map(tuple, harbor["path"][1]))
        assert len(shared) == 2
        assert sorted(max(abs(q), abs(r), abs(q + r)) for q, r in shared) == [2, 3]
    assert board.move(Action("MOVE_ROBBER", target=0, partner=2))[1] == {
        "hex": encoded["robber"], "victim": 2,
    }
    assert board.move(Action("PLAY_YEAR_OF_PLENTY", resource="WHEAT")) == [
        "play_year_of_plenty", ["grain"],
    ]


def test_open_seat_hypotheses_conserve_cards_and_respect_visible_trade_funding():
    view = _view()
    required = {1: (0, 1, 0, 0, 0)}
    sample = public_hand_sample(view, required, Random(4))
    assert sample == (view.hand, required[1], (0, 0, 0, 0, 1), ZERO)
    state = open_seat_state(view, OpenSeatBoard(view.board), seed=4, required=required)
    assert state["players"][0]["hand_size"] == 2
    assert state["players"][1]["hand"]["brick"] == 1
    with pytest.raises(PerceptionError, match="public card counts"):
        public_hand_sample(view, {1: (0, 2, 0, 0, 0)}, Random(4))
    assert len(discard_menu((2, 2, 0, 1, 0), 2)) == 5


def test_native_opening_seat_follows_prior_visible_placements():
    view = replace(
        _view(), context=DecisionContext("BUILD_INITIAL_SETTLEMENT", 0, 0, 0),
        buildings=(Building(0, 1), Building(7, 2), Building(19, 3)),
    )
    policy = object.__new__(LiveV13)
    policy.seat = 0
    policy.seats = None
    ordered = policy._ordered_view(view)
    assert ordered.player_id == ordered.context.actor == 3
    assert tuple(piece.owner for piece in ordered.buildings) == (0, 1, 2)
