from dataclasses import replace
from unittest.mock import Mock

import pytest
from test_goal_trade import _view
from test_simulator import grant, play_to_main

from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.planner.trade_timing import TradeRevisit
from colonist_rl.simulator import FourPlayerGame, corrected_game
from colonist_rl.training import _MatchDriver


@pytest.mark.parametrize(
    "timing,offered,expected",
    [
        ("after-abstention", False, True),
        ("after-abstention", True, False),
        ("after-refusal", False, False),
        ("after-refusal", True, False),
        ("second-window", False, True),
        ("second-window", True, True),
    ],
)
def test_only_the_configured_first_result_reopens_after_a_paid_road(timing, offered, expected):
    view = _view()
    ctx = view.context
    offer = TradeOffer("first", 0, 1, (1, 0, 0, 0, 0), (0, 1, 0, 0, 0)) if offered else None
    revisit = TradeRevisit(timing, ctx.turn_number, 0, offer)
    road = Action("BUILD_ROAD", target=1)
    for ineligible in (
        replace(ctx, has_rolled=False),
        replace(ctx, free_roads=1),
        replace(ctx, turn_number=ctx.turn_number + 1),
        replace(ctx, actor=1),
    ):
        revisit.after_action(ineligible, road)
        assert not revisit.ready
    if offered:
        accepted = replace(ctx, kind="TRADE_RESPONSE", actor=1, offer=offer)
        revisit.after_action(accepted, Action("ACCEPT_TRADE", offer_id=offer.offer_id))
        assert not revisit.ready
    revisit.after_action(ctx, road)
    assert revisit.ready == expected


@pytest.mark.parametrize(
    "timing,expected",
    [
        ("after-refusal", True),
        ("after-abstention", False),
        ("second-window", True),
    ],
)
def test_refusals_only_reopen_for_a_different_partner(timing, expected):
    view = _view()
    offer = TradeOffer("first", 0, 1, (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
    ctx = replace(view.context, kind="TRADE_RESPONSE", actor=1, offer=offer)
    revisit = TradeRevisit(timing, ctx.turn_number, 0, offer)
    action = Action("REJECT_TRADE", offer_id=offer.offer_id)
    revisit.after_action(replace(ctx, offer=replace(offer, offer_id="unrelated")), action)
    assert not revisit.ready
    revisit.after_action(ctx, action)
    assert revisit.ready == expected
    if expected:
        assert revisit.proposal_view(view).context.eligible_partners == (2, 3)
        assert view.context.eligible_partners == (1, 2, 3)


def test_timing_requires_a_focal_proposer_and_is_recorded_on_evaluations():
    with pytest.raises(ValueError, match="enabled focal planner"):
        evaluate_blocks(
            board_seeds=[413], candidate="heuristic", planner_trade_timing="second-window"
        )
    metrics = evaluate_blocks(
        board_seeds=[413],
        candidate="planner",
        max_game_steps=24,
        planner_trade_timing="after-abstention",
        planner_pricing="protected",
    )
    assert metrics["candidate_identity"].endswith("+protected-pricing-v1+exact-need-v1+after-abstention")


def test_a_second_pass_consumes_the_window_even_after_another_real_build():
    env = corrected_game()
    seat = play_to_main(env).player_id
    grant(env, seat, (2, 2, 0, 0, 0))
    driver = _MatchDriver(env, seat, 17, planner_trade_timing="after-abstention")
    actor = Mock()
    actor.propose.return_value = None
    for builds, expected in enumerate((1, 2, 2)):
        driver.maybe_offer(focal_policy=actor)
        driver.maybe_offer(focal_policy=actor)
        assert actor.propose.call_count == expected
        if builds < 2:
            road = next(a for a in driver.view.legal_actions if a.kind == "BUILD_ROAD")
            driver.step(road)
    assert driver.offers == 0


def test_deadline_aware_trade_step_reuses_the_selected_context(monkeypatch):
    import time

    now = 0.0
    before_engine_step = False
    engine_starts = []
    dispatch, observe, step = _MatchDriver.step, FourPlayerGame.observe, FourPlayerGame.step

    def tracked_dispatch(driver, action, **kwargs):
        nonlocal before_engine_step
        before_engine_step = driver._trade_revisit is not None
        return dispatch(driver, action, **kwargs)

    def slow_observation(env, *args, **kwargs):
        nonlocal now
        if before_engine_step:
            now = 2.0  # A second observation after the evaluator's deadline check would expire.
        return observe(env, *args, **kwargs)

    def tracked_engine_step(env, action):
        nonlocal now, before_engine_step
        if before_engine_step:
            engine_starts.append(now)
            before_engine_step = False
            now = 2.0  # End the run after this engine operation starts.
        return step(env, action)

    monkeypatch.setattr(time, "monotonic", lambda: now)
    monkeypatch.setattr(_MatchDriver, "step", tracked_dispatch)
    monkeypatch.setattr(FourPlayerGame, "observe", slow_observation)
    monkeypatch.setattr(FourPlayerGame, "step", tracked_engine_step)
    result = evaluate_blocks(
        board_seeds=[31], candidate="planner", planner_trade_timing="second-window", deadline=1.0
    )
    assert result["status"] == "incomplete"
    assert engine_starts == [0.0]


def test_two_rejections_ask_distinct_partners_and_stop():
    env = corrected_game()
    seat = play_to_main(env).player_id
    grant(env, seat, (1, 0, 0, 0, 0))
    driver = _MatchDriver(env, seat, 17, planner_trade_timing="after-refusal")

    def propose(view):
        return TradeOffer(
            str(view.context.version),
            seat,
            view.context.eligible_partners[0],
            (1, 0, 0, 0, 0),
            (0, 1, 0, 0, 0),
        )

    actor = Mock()
    actor.propose.side_effect = propose
    recipients = []
    for _ in range(2):
        driver.maybe_offer(focal_policy=actor)
        reply = driver.view
        recipients.append(reply.player_id)
        driver.step(next(a for a in reply.legal_actions if a.kind == "REJECT_TRADE"))
    driver.maybe_offer(focal_policy=actor)
    assert len(set(recipients)) == 2
    assert actor.propose.call_count == driver.focal_offers == 2
    assert driver.focal_offers_accepted == 0
