from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.race_ssl import (
    BANK,
    DIRECT,
    NONE,
    ForecastRow,
    analytic_forecast,
    forecast_targets,
    point_opportunity,
)


def view(version=10, turn=12, hand=(5, 1, 1, 0, 0), actions=(), buildings=None):
    board = BoardSpec.from_hexes([(0, 0), (1, 0)], ["WOOD", "ORE"], [6, 8])
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, version, turn, True),
        tuple(PublicPlayer(i, 3 + i, 6, 0) for i in range(4)),
        hand,
        (0,) * 5,
        (Building(0, 0),) if buildings is None else buildings,
        (Road(0, 0), Road(1, 0)),
        1,
        (Action("END_TURN"), *actions),
    )


def test_bank_opportunity_requires_geometry_and_an_exact_legal_trade():
    trade = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 1, 0))
    assert point_opportunity(view(actions=(trade,))) == BANK
    assert point_opportunity(view()) == NONE
    assert (
        point_opportunity(view(actions=(trade,), buildings=(Building(0, 0), Building(2, 1))))
        == NONE
    )
    assert point_opportunity(view(actions=(Action("BUILD_CITY", target=0),))) == DIRECT


def test_targets_only_read_until_next_own_post_roll_decision():
    start = view()
    same_turn = replace(start, context=replace(start.context, version=11))
    future = view(22, 16, actions=(Action("BUILD_CITY", target=0),))
    transient_gain = (3, 5, 5, 6)
    snapshots = ((11, (3, 4, 5, 6)), (16, transient_gain), (22, (3, 4, 5, 6)))
    labels = forecast_targets(
        tuple(ForecastRow(v, 0, 2) for v in (start, same_turn, future)),
        snapshots,
        terminated=True,
        winner=2,
    )
    assert (labels[0].point_opportunity, labels[0].site_open, labels[0].rival_point) == (
        DIRECT,
        True,
        True,
    )
    assert labels[0].rival_win is False
    assert labels[1] == labels[0]
    assert labels[2].point_opportunity is None and labels[2].rival_win is True


def test_truncation_censors_unknown_and_preserves_observed_gain():
    start = view()
    labels = forecast_targets(
        (ForecastRow(start, 0, 2),),
        ((11, (3, 5, 5, 6)),),
        terminated=False,
        winner=None,
    )
    assert labels[0].point_opportunity is None
    assert labels[0].site_open is None
    assert labels[0].rival_point is True
    assert labels[0].rival_win is None


def test_analytic_uses_four_roll_distribution_and_retains_trade_option():
    start = view(hand=(0, 0, 0, 2, 3))
    result = analytic_forecast(ForecastRow(start, 0, None))
    assert result.opportunity == (0.0, 1.0, 0.0)
    assert result.site_open is None
