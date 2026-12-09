import itertools
import sys

import pytest

from catan_bot.adapters.colonist.seat import FORMAT, BotSeat
from catan_bot.adapters.colonist.v10_release import REVISION, v10_seat_policy
from catan_bot.adapters.errors import PerceptionError
from catan_bot.adapters.observation_io import observation_to_dict
from catan_bot.opponents import HeuristicPolicy
from catan_bot.simulator import FourPlayerGame


def test_pinned_v10_handles_move_quote_and_finalization_in_shared_seat():
    game = FourPlayerGame()
    view = game.reset(7)
    opponents = [HeuristicPolicy(7 + seat) for seat in range(4)]
    decisions = itertools.count()
    current_alias = sys.modules.get("colonist_rl")
    with v10_seat_policy() as create_policy:
        policy = create_policy()
        assert policy.revision == REVISION
        assert policy.identity.endswith("+multi-offer-premium-ladder")
        assert create_policy() is not policy
        seat = BotSeat(view.player_id, policy)

        def ask(op, **fields):
            return seat.handle(
                {
                    "format": FORMAT,
                    "version": 1,
                    "decision_id": next(decisions),
                    "op": op,
                    "observation": observation_to_dict(view),
                    **fields,
                }
            )

        assert view.legal_actions[ask("move")["action_index"]].kind == "BUILD_SETTLEMENT"

        for _ in range(17):
            view = game.step(opponents[view.player_id].act(view)).observation
        terms = ask("quote", history={"remaining": 3})["proposal"]
        assert terms == {
            "audience": (1, 2, 3),
            "give": (1, 0, 0, 0, 0),
            "receive": (0, 0, 0, 1, 0),
        }
        quote = {
            "quote_id": "opening-trade",
            "version": view.context.version,
            "turn": view.context.turn_number,
            "proposer": view.player_id,
            **terms,
        }
        assert ask("finalize", quote=quote, willing=[3, 2])["partner"] == 2
        assert ask("quote", history={"remaining": 0})["proposal"] is None
    assert sys.modules.get("colonist_rl") is current_alias


def test_v10_loader_reports_the_missing_pinned_revision(tmp_path):
    with (
        pytest.raises(PerceptionError, match=r"git fetch origin tag v10\.0\.0"),
        v10_seat_policy(tmp_path),
    ):
        pytest.fail("release factory should not load without the pinned revision")
