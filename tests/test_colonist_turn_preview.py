from concurrent.futures import Future
from dataclasses import replace

from catan_bot.adapters.colonist import turn_preview
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, Building, DecisionContext, Observation, PublicPlayer


def position():
    return Observation(
        player_id=0,
        board=BoardSpec.standard(),
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 1, 1, 23, has_rolled=True),
        players=(PublicPlayer(0, 1, 2, 0, settlements_left=4),
                 *(PublicPlayer(i, 0, 0, 0) for i in range(1, 4))),
        hand=(1, 1, 0, 0, 0),
        development=ZERO,
        buildings=(Building(0, 0, 1),),
        roads=(),
        robber_tile=0,
        legal_actions=(),
        bank=(18, 18, 19, 19, 19),
        development_cards_remaining=25,
    )


def test_off_turn_menu_is_only_a_hypothetical_purchase_menu():
    view = position()
    projected = turn_preview.projected_turn(view)
    assert projected.context.actor == projected.context.turn_owner == view.player_id
    assert projected.context.has_rolled
    assert {action.kind for action in projected.legal_actions} == {"BUILD_ROAD", "END_TURN"}
    assert view.legal_actions == ()
    assert view.context.actor == 1
    rolled = replace(view, context=replace(view.context, actor=0, turn_owner=0))
    assert turn_preview.projected_turn(rolled) is None


def test_search_refreshes_and_cannot_publish_an_old_recommendation(monkeypatch):
    jobs = []

    class Executor:
        def submit(self, fn):
            future = Future()
            jobs.append((fn, future))
            return future

        def shutdown(self, **_):
            pass

    monkeypatch.setattr(turn_preview, "ThreadPoolExecutor", lambda **_: Executor())
    messages = []
    controller = turn_preview.TurnPreview(lambda view: lambda: view.legal_actions[0],
                                          lambda *message: messages.append(message))
    view = position()
    controller.observe(view)
    controller.observe(replace(view, context=replace(view.context, version=24)))
    assert len(jobs) == 1

    changed = replace(view, robber_tile=1)
    first_search, first = jobs[0]
    first.set_result(first_search())
    controller.observe(changed)
    assert len(jobs) == 2
    assert messages[-1][0] == "Looking at your current hand…"

    next_search, second = jobs[1]
    second.set_result(next_search())
    controller.observe(changed)
    assert messages[-1][0].startswith("I’d build a road")
    controller.observe(replace(changed, context=replace(changed.context, actor=0, turn_owner=0)))
    assert messages[-1] == (None, None)
    controller.close()


def test_hold_reports_the_actual_shortfall_without_a_model_call():
    view = replace(position(), hand=(1, 0, 0, 0, 0))
    projected = turn_preview.projected_turn(view)
    assert projected.legal_actions == (Action("END_TURN"),)
    assert turn_preview.describe_preview(projected, Action("END_TURN")) == (
        "I’d hold these cards.", "You’re 1 brick short of a road.",
    )
