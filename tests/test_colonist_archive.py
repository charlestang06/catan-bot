import gzip
import json
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

from catan_bot.adapters.capture import CaptureObservation
from catan_bot.adapters.colonist import archive, autoplay
from catan_bot.adapters.colonist.bridge_worker import BLOCKED_INPUT_EXIT
from catan_bot.adapters.colonist.staged_execution import ActionStage, LocatedUIControl, StagedCapture
from catan_bot.adapters.colonist.ui import UIControl, UIExecutionResult, UIState
from catan_bot.adapters.colonist.v13_live import LiveV13
from catan_bot.adapters.observation_io import observation_to_dict, view_from_dict
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, DecisionContext, Observation, PublicPlayer, Road

MATCH = "https://colonist.io/#archive-test"


@pytest.mark.parametrize(
    ("status", "locked", "retry", "exit_code"),
    [
        ("blocked", False, True, BLOCKED_INPUT_EXIT),
        ("blocked", True, True, 2),
        ("ambiguous", True, True, 2),
        ("blocked", False, False, 2),
    ],
)
def test_repeat_retry_requires_proof_that_no_input_was_sent(monkeypatch, status, locked, retry, exit_code):
    def watch(adapter, *_args, **_kwargs):
        adapter.needs_review = locked
        yield UIExecutionResult(status, Action("ROLL"), 1, 1, reason="fixture")

    monkeypatch.setattr(autoplay, "watch_seat", watch)
    args = SimpleNamespace(seat=0, actions=1, idle_timeout=2)
    browser = SimpleNamespace(screenshot=lambda: b"", click=lambda *_: None, read=lambda _: None)
    assert autoplay.run_watcher(
        args, browser, browser, raw_policy=object(), retry_blocked_input=retry,
    ) == exit_code


def test_worker_reload_and_partial_write_keep_one_verified_match_archive(tmp_path):
    checkpoint = tmp_path / "worker"
    first = archive.MatchArchive(tmp_path, MATCH, seat=0, policy="v13", checkpoint=checkpoint)
    first.record("input_dispatched", {"control_id": "roll"})
    first.record("execution", {"action": {"kind": "ROLL"}, "status": "committed"})
    first.close()
    with first.path.open("ab") as file:
        file.write(b'{"kind":"unfinished')
    assert [record["kind"] for record in archive.records(first.path)] == [
        "match", "worker", "input_dispatched", "execution",
    ]

    second = archive.MatchArchive(tmp_path, MATCH, seat=0, policy="v13", checkpoint=checkpoint)
    assert first.path == second.path
    assert first.worker != second.worker
    second.record("execution", {"action": {"kind": "END_TURN"}, "status": "committed"})
    second.record("game_end", {"winner": 0, "committed": 1})
    expected = second.path.read_bytes()
    compressed = second.finish()
    assert gzip.decompress(compressed.read_bytes()) == expected
    assert not first.path.exists()
    assert [record["kind"] for record in archive.records(compressed)] == [
        "match", "worker", "input_dispatched", "execution", "worker", "execution", "game_end",
    ]
    timeline = archive.records(compressed)
    summary = archive.gameplay_summary(next(timeline), timeline)
    assert summary["worker_sessions"] == 2
    assert summary["committed_actions"] == 2
    assert summary["result"]["committed"] == 1


def test_attached_watcher_archives_policy_input_browser_result_and_exact_native_wire(tmp_path, monkeypatch, capsys):
    end = Action("END_TURN")
    before = Observation(
        player_id=0, board=BoardSpec.standard(), rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 1, has_rolled=True),
        players=tuple(PublicPlayer(seat, 0, 0, 0) for seat in range(4)),
        hand=ZERO, development=ZERO, buildings=(), roads=(), robber_tile=0,
        legal_actions=(end, Action("BUY_DEVELOPMENT_CARD")), bank=(19,) * 5,
        development_cards_remaining=25,
    )
    after = replace(before, context=DecisionContext("GAME_END", 1, 1, 2), legal_actions=())
    requests = []
    depth = {"visits": 2048, "max_turns": 2, "mean_turns": 1.125, "max_actions": 6, "mean_actions": 3.5}
    response = {
        "type": "decide", "game_id": "colonist-live-0", "n": 0, "action": ["end_turn"], "search_depth": depth,
    }
    ready = {"type": "ready", "game_id": "colonist-live-0"}
    worker = SimpleNamespace(
        send=requests.append, close=lambda **_: None,
        receive=lambda _: ready if requests[-1]["type"] == "before" else response,
        name="lanzenbrecher-ismcts-fair-2048it-b16-serial", needs="truth", observe=True,
    )
    compact = SimpleNamespace(
        upstream_driver=lambda _: SimpleNamespace(OpenSeatAgent=lambda *_: worker),
        DECIDE_MS=100,
    )

    @contextmanager
    def factory(*_):
        with ExitStack() as cleanup:
            policy = LiveV13(0, compact, None, tmp_path, None, cleanup)
            policy.finish_game = lambda _: {"native_decisions": 1}
            yield lambda _: policy

    class Browser:
        view = before

        def screenshot(self):
            return b"test frame"

        def click(self, x, y):
            assert (x, y) == (10, 20)
            self.view = after

        def read(self, _):
            version = self.view.context.version
            control = UIControl("end", version, end, "click")
            stages = (ActionStage(LocatedUIControl(control, (10, 20))),) if self.view is before else ()
            return StagedCapture(
                CaptureObservation(self.view, 1.0, True, True),
                UIState(version, version, self.view.context.kind), stages=stages,
            )

    monkeypatch.setattr(autoplay, "seat_policy_factory", factory)
    browser = Browser()
    journal = archive.MatchArchive(tmp_path, MATCH, seat=0, policy="v13")
    args = SimpleNamespace(policy="v13", model_factory=None, seat=0, actions=1, idle_timeout=2)
    assert autoplay.run_watcher(
        args, browser, browser, terminal_winner=lambda: 1, terminal_score=lambda: 10, replay_archive=journal,
    ) == 0
    saved = list(archive.records(journal.path.with_suffix(".jsonl.gz")))
    assert [row["payload"] for row in saved if row["kind"] == "native_request"] == json.loads(json.dumps(requests))
    assert [row["payload"] for row in saved if row["kind"] == "native_reply"] == [ready, response]
    assert [request["type"] for request in requests] == ["before", "decide"]
    assert requests[0]["budget"]["threads"] == 4
    frames = [row for row in saved if row["kind"] == "frame"]
    assert [view_from_dict(row["observation"]) for row in frames] == [before, after]
    assert [(row["bank_visible"], row["deck_visible"]) for row in frames] == [(True, True)] * 2
    policy_input = next(row["observation"] for row in saved if row["kind"] == "policy_observation")
    assert view_from_dict(policy_input) == before
    assert sum(row["kind"] == "input_dispatched" for row in saved) == 1
    assert next(row["status"] for row in saved if row["kind"] == "execution") == "committed"
    assert saved[-1]["winner_score"] == 10

    capsys.readouterr()
    assert archive.main([str(journal.path.with_suffix(".jsonl.gz")), "--native-wire"]) == 0
    wire = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["kind"] for row in wire] == ["native_request", "native_reply", "native_request", "native_reply"]
    assert wire[2]["payload"] == requests[1]
    assert archive.main([str(journal.path.with_suffix(".jsonl.gz")), "--search-depth"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "worker": wire[3]["worker"], "game_id": "colonist-live-0", "n": 0, "action": ["end_turn"],
        "search_depth": depth,
    }


def test_gameplay_summary_counts_visible_offers_and_keeps_waits_separate(tmp_path, capsys):
    journal = archive.MatchArchive(tmp_path, MATCH, seat=0, policy="v13")
    action = {"kind": "OFFER_TRADE", "give": [1, 0, 0, 0, 0], "receive": [0, 1, 0, 0, 0]}
    for receipt in ([], ["visible offer row-1"], ["visible offer row-1"]):
        journal.record("execution", {"action": action, "status": "pending", "evidence": receipt})
    for status, row_id in (("committed", "row-1"), ("committed", "unknown"), ("pending", "row-2")):
        journal.record("execution", {
            "action": {"kind": "FINALIZE_TRADE", "offer_id": row_id}, "status": status, "evidence": [],
        })
    journal.record("wait", {"action": "ROLL", "reason": "waiting for a verified action result"})
    journal.record("frame", {"observation": {"observation": {"development": [0, 0, 1, 0, 0]}}})
    journal.record("native_request", {"payload": {
        "type": "decide", "legal": [["play_monopoly", "ore"], ["play_monopoly", "wool"], ["play_knight"]],
    }})
    journal.record("native_reply", {"payload": {"type": "decide", "action": ["play_knight"]}})
    journal.record("game_end", {"winner": 0})

    assert archive.main([str(journal.finish()), "--gameplay"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["result"]["winner"] == 0
    assert summary["actions"] == {
        "OFFER_TRADE": {"pending": 3}, "FINALIZE_TRADE": {"committed": 2, "pending": 1},
    }
    assert summary["development_at_last_frame"]["MONOPOLY"] == 1
    assert summary["native_development_menus"] == {"play_knight": 1, "play_monopoly": 1}
    assert summary["native_development_selections"] == {"play_knight": 1}
    assert summary["posted_offer_sizes"] == [{"cards_offered": 1, "cards_requested": 1, "count": 1}]
    assert summary["finalized_posted_offer_sizes"] == [{"cards_offered": 1, "cards_requested": 1, "count": 1}]
    assert summary["action_waits"] == [{"action": "ROLL", "reason": "waiting for a verified action result", "count": 1}]


def test_gameplay_summary_distinguishes_trade_reply_receipts():
    receipts = [
        ("ACCEPT_TRADE", "pending", "visible reply marker", None),
        ("ACCEPT_TRADE", "pending", "accept control cleared on the same offer", None),
        ("ACCEPT_TRADE", "committed", "verified ACCEPT_TRADE commitment", None),
        ("ACCEPT_TRADE", "pending", "offer panel closed", None),
        ("REJECT_TRADE", "pending", "reject control cleared on the same offer", None),
        ("REJECT_TRADE", "pending", None, "Rejection acknowledgement did not appear"),
        ("REJECT_TRADE", "pending", None, None),
        ("COUNTER_TRADE", "pending", "visible revised row matches the submitted counteroffer", None),
        ("COUNTER_TRADE", "pending", None, "Counteroffer acknowledgement did not appear"),
    ]
    timeline = (
        {
            "kind": "execution",
            "action": {"kind": action},
            "status": status,
            "evidence": [receipt] if receipt else [],
            "reason": reason,
        }
        for action, status, receipt, reason in receipts
    )

    summary = archive.gameplay_summary({"url": MATCH}, timeline)

    assert summary["trade_replies"] == {
        "ACCEPT_TRADE": {"reply_marked": 1, "accept_control_cleared": 1, "committed": 1, "offer_closed": 1},
        "REJECT_TRADE": {"reject_control_cleared": 1, "unacknowledged": 1, "pending": 1},
        "COUNTER_TRADE": {"counter_row_visible": 1, "unacknowledged": 1},
    }


def test_gameplay_summary_counts_transfers_after_a_trade_reply_without_double_counting_frames():
    def trade(sequence, *, actor=1, recipient=0):
        return {
            "kind": "DOMESTIC_TRADE", "sequence": sequence, "actor": actor, "recipient": recipient,
            "give": [0, 1, 0, 0, 0], "receive": [1, 0, 0, 0, 0],
        }

    def frame(*events):
        return {"kind": "frame", "observation": {"observation": {
            "player_id": 0, "development": [0, 0, 0, 0, 0], "events": events,
        }}}

    prior = trade(0)
    paid_later = trade(8)
    unrelated = trade(9, actor=1, recipient=2)
    timeline = [
        {"kind": "worker"},
        frame(prior),
        {"kind": "execution", "action": {"kind": "ACCEPT_TRADE"}, "status": "pending",
         "evidence": ["accept control cleared on the same offer"]},
        frame(prior, paid_later),
        frame(prior, paid_later, unrelated),
        {"kind": "worker"},
        frame(trade(0)),
        frame(trade(0), trade(4)),
    ]

    summary = archive.gameplay_summary({"url": MATCH}, timeline)

    assert summary["verified_domestic_transfers"] == 2
    assert summary["trade_replies"] == {"ACCEPT_TRADE": {"accept_control_cleared": 1}}


def test_gameplay_summary_tracks_choices_when_development_cards_were_legal():
    def menu(version, rolled, *legal):
        return {
            "kind": "policy_observation",
            "observation": {"observation": {
                "context": {"version": version, "has_rolled": rolled},
                "legal_actions": [{"kind": kind} for kind in legal],
            }},
        }

    def select(version, kind):
        return {"kind": "policy_selected", "version": version, "action": {"kind": kind}}

    timeline = [
        menu(7, False, "ROLL", "PLAY_KNIGHT_CARD"),
        select(7, "ROLL"),
        menu(8, True, "PLAY_KNIGHT_CARD", "PLAY_YEAR_OF_PLENTY", "PLAY_YEAR_OF_PLENTY"),
        select(8, "PLAY_YEAR_OF_PLENTY"),
        menu(9, True, "END_TURN", "PLAY_ROAD_BUILDING"),
        select(10, "END_TURN"),
        menu(11, True, "END_TURN", "PLAY_ROAD_BUILDING"),
        {"kind": "worker"},
        select(11, "END_TURN"),
    ]

    summary = archive.gameplay_summary({"url": MATCH}, timeline)

    assert summary["development_decisions"] == {
        "PLAY_KNIGHT_CARD": {"before_roll": {"ROLL": 1}, "after_roll": {"PLAY_YEAR_OF_PLENTY": 1}},
        "PLAY_YEAR_OF_PLENTY": {"after_roll": {"PLAY_YEAR_OF_PLENTY": 1}},
    }
    assert summary["native_development_selections"] == {}
    assert summary["committed_actions"] == 0


def test_gameplay_summary_counts_turn_receipts_across_subphases_and_worker_reload():
    def ledger(prompt):
        return {"kind": "visible_ledger", "ledger": {"prompt": prompt}}

    def commit(action):
        return {"kind": "execution", "action": {"kind": action}, "status": "committed"}

    timeline = [
        ledger("Roll Dice"),
        ledger("Place Robber"),
        ledger("Roll Dice"),
        commit("ROLL"),
        ledger("Red is rolling dice"),
        commit("END_TURN"),  # The staged executor confirms after control passes.
        ledger("Roll Dice"),
        commit("ROLL"),
        ledger("Red is rolling dice"),
        ledger("Roll Dice"),
        {"kind": "worker"},
        ledger("Roll Dice"),
        ledger("Red is rolling dice"),
        {"kind": "worker"},
        ledger("Roll Dice"),
        {"kind": "game_end", "winner": 0},
    ]

    summary = archive.gameplay_summary({"url": MATCH}, timeline)

    assert summary["observed_regular_turns"] == {
        "rolled_and_ended": 1, "missing_end_receipt": 1, "interrupted": 1,
        "missing_both_receipts": 1, "match_ended": 1,
    }


def test_gameplay_summary_includes_a_turn_first_seen_after_the_roll():
    view = {
        "player_id": 0,
        "development": [0, 0, 0, 0, 0],
        "context": {"kind": "PLAY_TURN", "actor": 0, "turn_owner": 0, "has_rolled": True},
    }
    own_turn = {"kind": "frame", "observation": {"observation": view}}
    opponent_view = {**view, "context": {**view["context"], "actor": 1, "turn_owner": 1}}
    opponent_turn = {"kind": "frame", "observation": {"observation": opponent_view}}
    timeline = [
        {"kind": "worker"},
        {"kind": "visible_ledger", "ledger": {"prompt": "Your Turn"}},
        own_turn,
        own_turn,
        {"kind": "execution", "status": "committed", "action": {"kind": "END_TURN"}},
        {"kind": "visible_ledger", "ledger": {"prompt": "Blue is rolling dice"}},
        opponent_turn,
    ]

    summary = archive.gameplay_summary({"url": MATCH}, timeline)

    assert summary["observed_regular_turns"] == {"missing_roll_receipt": 1}
    restarted_during_turn = [
        {"kind": "visible_ledger", "ledger": {"prompt": "Roll Dice"}},
        {"kind": "execution", "status": "committed", "action": {"kind": "ROLL"}},
        *timeline,
    ]
    summary = archive.gameplay_summary({"url": MATCH}, restarted_during_turn)
    assert summary["observed_regular_turns"] == {"interrupted": 1}


def test_gameplay_summary_reports_own_score_and_terminal_frame_separately():
    view = {
        "player_id": 2,
        "development": [1, 0, 0, 0, 2],
        "context": {"kind": "PLAY_TURN"},
        "players": [{"player_id": 2, "victory_points": 6}, {"player_id": 0, "victory_points": 8}],
    }
    frame = {"kind": "frame", "observation": {"observation": view}}
    end = {"kind": "game_end", "winner": 0, "winner_score": 10}

    last_live = archive.gameplay_summary({"url": MATCH}, (frame, end))
    view["context"]["kind"] = "GAME_END"
    terminal = archive.gameplay_summary({"url": MATCH}, (frame, end))

    assert last_live["own_score_at_last_frame"] == {"public": 6, "hidden": 2, "total": 8, "terminal_frame": False}
    assert terminal["own_score_at_last_frame"] == {"public": 6, "hidden": 2, "total": 8, "terminal_frame": True}
    assert terminal["result"]["winner_score"] == 10


def test_gameplay_summary_reports_settlement_available_after_one_bank_trade():
    board = BoardSpec.standard()
    buy = Action("BUY_DEVELOPMENT_CARD")
    brick_trade = Action("MARITIME_TRADE", give=(0, 0, 0, 4, 0), receive=(0, 1, 0, 0, 0))
    ore_trade = replace(brick_trade, receive=(0, 0, 0, 0, 1))
    view = Observation(
        player_id=0, board=board, rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 7, has_rolled=True),
        players=tuple(PublicPlayer(seat, 0, 0, 0) for seat in range(4)),
        hand=(2, 0, 1, 8, 1), development=ZERO, buildings=(), roads=(Road(0, 0),),
        robber_tile=0, legal_actions=(buy, brick_trade, ore_trade), bank=(19,) * 5,
    )
    menu = {"kind": "policy_observation", "observation": observation_to_dict(view)}
    select = {"kind": "policy_selected", "worker": "worker", "version": 7}
    purchase = {"kind": buy.kind}
    brick = {"kind": brick_trade.kind, "give": list(brick_trade.give), "receive": list(brick_trade.receive)}
    ore = {"kind": ore_trade.kind, "give": list(ore_trade.give), "receive": list(ore_trade.receive)}
    timeline = tuple(row for action in (purchase, brick, ore) for row in (menu, {**select, "action": action}))
    summary = archive.gameplay_summary({"url": MATCH}, timeline)
    assert summary["settlement_alternatives_at_purchase_or_trade"] == [
        {"worker": "worker", "version": 7, "selected": action, "sites": tuple(sorted(board.edges[0])),
         "trades": [{"give": brick_trade.give, "receive": brick_trade.receive}]}
        for action in (purchase, ore)
    ]


def test_build_review_tracks_deferred_site_until_first_verified_build():
    buy = Action("BUY_DEVELOPMENT_CARD")
    view = Observation(
        player_id=0, board=BoardSpec.standard(), rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 430, has_rolled=True),
        players=tuple(PublicPlayer(seat, 0, 0, 0) for seat in range(4)),
        hand=(1, 1, 2, 2, 3), development=ZERO, buildings=(), roads=(),
        robber_tile=0, legal_actions=(buy, Action("BUILD_SETTLEMENT", target=40),
                                    Action("BUILD_CITY", target=2), Action("BUILD_CITY", target=3)),
    )

    def receipt(version, kind, target=None, status="committed"):
        return {"kind": "execution", "worker": "w", "version": version, "status": status,
                "action": {"kind": kind, "target": target}}

    timeline = (
        {"kind": "policy_observation", "observation": observation_to_dict(view)},
        {"kind": "policy_selected", "worker": "w", "version": 430, "action": {"kind": buy.kind}},
        receipt(431, "BUILD_SETTLEMENT", 40, "pending"),
        receipt(448, "ROLL"),
        receipt(450, "BUILD_SETTLEMENT", 39),
        receipt(451, "BUILD_SETTLEMENT", 40),
    )
    summary = archive.gameplay_summary({"url": MATCH}, timeline)
    assert summary["direct_build_decisions"] == {
        "BUILD_SETTLEMENT": {buy.kind: 1}, "BUILD_CITY": {buy.kind: 1},
    }
    choice, = summary["settlement_alternatives_at_purchase_or_trade"]
    assert choice["later_verified_settlement"] == {
        "worker": "w", "version": 451, "site": 40, "intervening_roll_receipts": 1,
    }
