from dataclasses import replace
from types import SimpleNamespace

from catan_bot.adapters.colonist.autoplay import watch_seat
from catan_bot.adapters.colonist.handoff import HumanHandoff, describe_action
from catan_bot.adapters.colonist.ui import UIExecutionResult
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, DecisionContext, Observation, TradeOffer


def observation(action):
    return Observation(
        player_id=0, board=BoardSpec.standard(), rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 4),
        players=(), hand=(1, 0, 0, 0, 0), development=ZERO, buildings=(), roads=(),
        robber_tile=0, legal_actions=(action,),
    )


def test_handoff_describes_trade_from_the_guests_side_and_lists_card_picks():
    action = Action("ACCEPT_TRADE", offer_id="trade")
    offer = TradeOffer("trade", 2, 0, (0, 0, 1, 0, 0), (1, 0, 0, 0, 0))
    view = replace(observation(action), context=DecisionContext("TRADE_RESPONSE", 0, 2, 4, offer=offer))
    assert describe_action(action, view, {2: "Ada"}) == (
        "Mark willing to trade. Ada. Give 1 lumber. Receive 1 wool"
    )
    plenty = Action("PLAY_YEAR_OF_PLENTY", resource="WOOD", second_resource="ORE")
    assert describe_action(plenty, view, {}) == "Play year of plenty. lumber + ore"


def test_handoff_checks_ambiguous_action_again_after_the_human_resolves_it(capsys):
    action = Action("BUY_DEVELOPMENT_CARD")
    before = observation(action)
    resolved = replace(before, hand=ZERO, development=(1, 0, 0, 0, 0))
    result = UIExecutionResult("ambiguous", action, 4, 7, reason="Waiting for the card")
    panels = []
    removed = []
    checked = []

    class Page:
        url = "https://colonist.io/#solo"

        def is_closed(self):
            return False

        def evaluate(self, script, value):
            if "action" not in value:
                removed.append(value)
                return
            panels.append(dict(value))
            return len(panels) in (2, 4)

        def bring_to_front(self):
            pass

        def wait_for_timeout(self, milliseconds):
            assert milliseconds == 250

    page = Page()
    policy = object()

    def resume(candidate, *, verify_handoff):
        checked.append(candidate)
        verify_handoff(resolved if len(checked) == 2 else before)
        return candidate

    reader = SimpleNamespace(
        transport=SimpleNamespace(page=page, match_url=page.url),
        resume_policy=resume,
        handoff_player_names=dict,
    )
    assert HumanHandoff(reader, after=12).recover(policy, before, result.reason, result) is policy
    assert checked == [policy, policy]
    assert len(removed) == 1
    assert panels[0]["action"] == "Buy development card"
    assert "may have reached Colonist" in panels[0]["instruction"]
    assert "Resolve it in the game" in panels[2]["error"]
    assert '"status": "human_handoff"' in capsys.readouterr().out


def test_watcher_releases_the_input_lock_only_after_verified_human_handback():
    action = Action("ROLL")
    before = observation(action)
    after = replace(before, context=replace(before.context, version=5, has_rolled=True))
    ambiguous = UIExecutionResult("ambiguous", action, 4, 7, reason="Waiting for the dice")
    committed = UIExecutionResult("committed", Action("END_TURN"), 4, 8, after, ("turn passed",))
    controller = SimpleNamespace(act=lambda _: action)
    resumed = SimpleNamespace(act=lambda _: Action("END_TURN"))
    calls = []
    read = iter((before, replace(after, legal_actions=(committed.action,))))

    def play(policy):
        assert adapter.needs_review is False
        calls.append("bot")
        chosen = policy.act(before if len(calls) == 1 else adapter.capture.observation)
        if chosen == action:
            adapter.needs_review = True
            return ambiguous
        return committed

    def observe():
        adapter.capture = SimpleNamespace(observation=next(read))
        return adapter

    def handoff(view, reason, result):
        assert adapter.needs_review is True
        assert (view, reason, result) == (before, ambiguous.reason, ambiguous)
        calls.append("human")
        return resumed

    adapter = SimpleNamespace(observe=observe, play_action=play, needs_review=False)
    outcomes = tuple(watch_seat(
        adapter, controller, seat=0, max_actions=1, idle_timeout=None,
        commits_only=True, handoff=handoff,
    ))
    assert outcomes == (ambiguous, committed)
    assert calls == ["bot", "human", "bot"]


def test_decision_audit_distinguishes_an_empty_menu_from_a_policy_selection():
    action = Action("ROLL")
    ready = observation(action)
    empty = replace(ready, legal_actions=())
    views = iter((empty, empty, ready))
    events = []

    def observe():
        return SimpleNamespace(
            capture=SimpleNamespace(observation=next(views)),
            controls=(), stages=(), ui=SimpleNamespace(dialog_stage=None),
        )

    def play(policy):
        after = replace(ready, context=replace(ready.context, has_rolled=True, version=5))
        return UIExecutionResult("committed", policy.act(ready), 4, 7, after, ("dice rolled",))

    adapter = SimpleNamespace(observe=observe, play_action=play)
    list(watch_seat(
        adapter, SimpleNamespace(act=lambda _: action), seat=0, max_actions=1, idle_timeout=2,
        decision_audit=lambda status, record: events.append((status, record)),
    ))

    assert [status for status, _ in events] == ["decision_menu", "decision_menu", "decision_selected"]
    assert events[0][1]["adapter_actions"] == []
    (offered,) = events[1][1]["adapter_actions"]
    assert offered["kind"] == "ROLL"
    assert events[1][1]["policy_actions"] == [offered]
    assert events[2][1]["selected"] == offered


def test_bridge_recovers_only_cleared_input_on_original_board():
    import pytest
    from catan_bot.adapters.colonist.attached_frames import AttachedFrames
    from catan_bot.adapters.errors import PerceptionError

    discard = Action("DISCARD_BATCH", give=(1, 0, 0, 0, 0))
    before = observation(discard)
    ledger = SimpleNamespace(offers=(), discard=None, composer=None, prompt="Your Turn")
    current = before

    def resume(policy, *, verify_handoff, **kwargs):
        verify_handoff(current)
        return policy

    reader = SimpleNamespace(
        seat=0, transport=SimpleNamespace(read_ledger=lambda: ledger), resume_policy=resume,
    )
    recover = AttachedFrames.resume_expired_input
    with pytest.raises(PerceptionError, match="unresolved"):
        recover(reader, 1, before, action=discard)
    current = replace(before, hand=ZERO, legal_actions=())
    assert recover(reader, 1, before, action=discard) == 1
    reply = Action("ACCEPT_TRADE", offer_id="old")
    before = replace(before, context=DecisionContext("TRADE_RESPONSE", 0, 2, 4))
    ledger.offers = ("old",)
    with pytest.raises(PerceptionError, match="active"):
        recover(reader, 1, before, action=reply)
    ledger.offers = ()
    assert recover(reader, 1, before, action=reply) == 1
    current = replace(current, player_id=1)
    with pytest.raises(PerceptionError, match="seat changed"):
        recover(reader, 1, before, action=reply)


def test_expired_counter_closes_only_the_matching_draft():
    import pytest
    from catan_bot.adapters.colonist.attached_frames import AttachedFrames
    from catan_bot.adapters.colonist.canvas_counter import counter_contents
    from catan_bot.adapters.errors import PerceptionError

    action = Action("COUNTER_TRADE", offer_id="old", give=(1, 0, 0, 0, 0), receive=(0, 1, 0, 0, 0))
    before = replace(observation(action), context=DecisionContext("TRADE_RESPONSE", 0, 2, 4))
    draft = SimpleNamespace(exact=True, give=action.give, receive=action.receive, give_any=0, receive_any=0)
    ledger = SimpleNamespace(offers=(), discard=None, composer=draft, prompt="Blue's Turn")
    closed = []

    def resume(policy, *, verify_handoff, **kwargs):
        verify_handoff(replace(before, legal_actions=()))
        return policy

    reader = SimpleNamespace(
        seat=0, transport=SimpleNamespace(read_ledger=lambda: ledger), resume_policy=resume,
        intent=SimpleNamespace(action=action, counter_initial_draft=counter_contents(draft), clicked=0),
        _close_trade_draft=lambda *args, **kwargs: closed.append(args),
    )
    draft.receive = ZERO
    with pytest.raises(PerceptionError, match="unrelated draft"):
        AttachedFrames.resume_expired_input(reader, 1, before, action=action)
    assert not closed
    draft.receive = action.receive
    assert AttachedFrames.resume_expired_input(reader, 1, before, action=action) == 1
    assert closed == [(ledger, action.give, action.receive)]
