from types import SimpleNamespace as NS

import pytest

from colonist_rl.contracts import Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.bank_settlement import BankSettlement

END = Action("END_TURN")
BANK = Action("MARITIME_TRADE", give=(0, 0, 0, 0, 4), receive=(1, 0, 0, 0, 0))
PORT = Action("MARITIME_TRADE", give=(0, 0, 0, 0, 3), receive=(1, 0, 0, 0, 0))


def position():
    return NS(
        player_id=0,
        schema_version=1,
        hand=(0, 1, 1, 1, 4),
        legal_actions=(END, BANK, PORT),
        context=NS(
            kind="PLAY_TURN",
            actor=0,
            turn_owner=0,
            has_rolled=True,
            free_roads=0,
            discard_remaining=0,
            offer=None,
            turn_number=12,
        ),
        board=NS(
            version="hex-v1",
            edges=((0, 1), (1, 2), (2, 3)),
            tiles=(NS(number=6),),
            tile_vertices=((1,),),
        ),
        buildings=(),
        roads=(NS(owner=0, edge=0), NS(owner=1, edge=2)),
        players=[NS(player_id=i, settlements_left=4, roads_left=13) for i in range(2)],
    )


@pytest.mark.parametrize("mode,trade", [("selective", PORT), ("forced", BANK)])
def test_commits_then_builds_at_the_contested_site(mode, trade):
    view = position()
    rule = BankSettlement(mode)
    assert rule.choose(view, END) is trade
    build = Action("BUILD_SETTLEMENT", target=1)
    view.legal_actions = (END, build)
    assert rule.choose(view, END) is build


def test_selective_keeps_other_spending_and_expires_a_stale_target():
    view = position()
    rule = BankSettlement("selective")
    city = Action("BUILD_CITY", target=4)
    assert rule.choose(view, city) is city
    assert rule.choose(view, END) is PORT
    view.context.turn_number += 4
    view.legal_actions = (END, Action("BUILD_SETTLEMENT", target=1))
    assert rule.choose(view, END) is END


def test_mode_identity_and_default():
    assert PlannerPolicy().identity == PlannerPolicy(bank_settlement="off").identity
    assert PlannerPolicy(bank_settlement="selective").identity.endswith(
        "+bank-settlement-selective"
    )
    with pytest.raises(ValueError, match="bank settlement"):
        PlannerPolicy(bank_settlement="invalid")
