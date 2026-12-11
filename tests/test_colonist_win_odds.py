from dataclasses import replace
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist.win_odds import WinOdds, score_win_odds
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    VisibleEvent,
)


def position():
    return Observation(
        player_id=0, board=BoardSpec.standard(), rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 1, 1, 23, turn_number=3, has_rolled=True),
        players=(PublicPlayer(0, 1, 0, 0, settlements_left=4), PublicPlayer(1, 0, 3, 0),
                 PublicPlayer(2, 0, 3, 0), PublicPlayer(3, 0, 3, 0)),
        hand=ZERO, development=ZERO, buildings=(Building(9, 0, 1),), roads=(), robber_tile=0,
        legal_actions=(), bank=(17, 17, 17, 17, 18), development_cards_remaining=25,
        events=(VisibleEvent(31, "DICE_ROLL", actor=1, count=8),),
    )


def test_score_uses_four_seat_rows_and_no_hypothetical_trade():
    packets = []

    def ask(packet):
        packets.append(packet)
        row = [0.5, 0.25, 0.15, 0.1] if len(packets) == 1 else [0.3, 0.35, 0.25, 0.1]
        return {"native_rows": 1, "estimates": [], "probabilities": row}

    odds = score_win_odds(position(), ask)
    assert len(packets) == 2
    assert odds == pytest.approx((0.4, 0.3, 0.2, 0.1))
    assert all(p["audit"] and not p["deals"] and p["roll"] == 8 for p in packets)
    assert all(p["worlds"][0]["state"]["on_turn"] == 1 for p in packets)
    with pytest.raises(ValueError, match="probability reply"):
        score_win_odds(position(), lambda _: {"native_rows": 1, "probabilities": [0.6, 0.5, 0.1, 0.2]})


def test_verified_positions_are_deduplicated_and_archived_in_order():
    records, updates = [], []

    class Worker:
        def ask(self, _):
            return {"native_rows": 1, "estimates": [], "probabilities": [0.4, 0.3, 0.2, 0.1]}

        def close(self):
            pass

    odds = WinOdds(Worker, lambda *args: updates.append(args), lambda: {0: "You"},
                   lambda kind, fields: records.append((kind, fields)))

    def observe(view, revision):
        odds.observe(SimpleNamespace(capture=SimpleNamespace(observation=view, stable=True),
                                     ui=SimpleNamespace(revision=revision)))

    view = position()
    observe(view, 4)
    observe(view, 5)
    finished = replace(view, context=replace(view.context, kind="GAME_END", version=24))
    observe(finished, 6)
    odds.close()
    assert [item[1]["revision"] for item in records] == [4, 6]
    assert records[0][1]["event_sequence"] == 31
    assert records[1][1]["probabilities"] == (0, 1, 0, 0)
    assert updates[-1][2] is True
    assert updates[-1][0][0]["name"] == "You"
