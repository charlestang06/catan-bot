"""Combine visible renderer metadata and the rendered page for attached play."""

from __future__ import annotations

import json
import re
from random import Random
from time import monotonic, sleep

from ...contracts import ZERO
from ..errors import PerceptionError, PerceptionPending
from .attached_board import (
    DETACH_RENDER_OBSERVER,
    INSTALL_RENDER_OBSERVER,
    read_attached_confirmation,
    read_attached_position,
)
from .canvas_counter import QUICK_TRADE_ACTIONS, TAKE_COUNTER, counter_contents, counter_draft
from .canvas_development import DevelopmentTurn
from .canvas_opening import OpeningFrames, _seat_ids
from .canvas_turn import BUILD_PROMPTS, CanvasReceipts
from .transitions import verifies_commit

INPUT_DELAY_SEED = 42
REGULAR_DELAY_MS = (75, 150)
_TRADE_COMPOSER_SETTLE_SECONDS = 0.2
_TRADE_CLICK_GAP_SECONDS = 0.2
INPUT_PAUSE_SECONDS = 0.5
_TRADE_ACTIONS = QUICK_TRADE_ACTIONS | {"OFFER_TRADE"}
_IMMEDIATE_TRADE_REPLIES = frozenset({"ACCEPT_TRADE", "REJECT_TRADE", TAKE_COUNTER})


class AttachedFrames(OpeningFrames):
    """Use the shared watcher with browser objects as evidence instead of images."""

    def __init__(self, transport, seat, *, normal=False, action_pause=0):
        super().__init__(transport, seat, normal=normal)
        transport._check()
        if not transport.page.evaluate(INSTALL_RENDER_OBSERVER):
            raise PerceptionError("the attached match has no supported visible board renderer")
        self._scene = None
        self.action_pause = action_pause
        self._next_read = 0
        self._read_timing = Random(INPUT_DELAY_SEED)
        self._reading_trade = False
        self._trade_composer_ready_at = 0
        self._next_trade_input = 0

    def close(self):
        page = self.transport.page
        if not page.is_closed() and page.url == self.transport.match_url:
            page.evaluate(DETACH_RENDER_OBSERVER)

    def screenshot(self):
        raise PerceptionError("attached gameplay does not take screenshots")

    def can_reload(self):
        if self.intent is not None:
            return False
        if self._sample is None:
            return True
        ledger = self._sample[1]
        return (
            not (ledger.composer or ledger.card_dialog or ledger.robbery or ledger.offers)
            and ledger.prompt not in BUILD_PROMPTS
            and not (ledger.discard and any(ledger.discard.selected))
            and not any(item["name"] == "bg_button" for item in self._scene or ())
        )

    def resume_expired_input(self, policy, previous, *, action=None, on_wait=None):
        """Before handing off, rebuild a cleared discard or expired incoming reply."""
        discard = action is not None and action.kind == "DISCARD_BATCH"
        if not discard and (
            action is None or action.kind not in ("ACCEPT_TRADE", "REJECT_TRADE", "COUNTER_TRADE")
            or previous.context.turn_owner == self.seat
        ):
            raise PerceptionError("action requires manual verification")

        def verify(current):
            if (current.player_id, current.board) != (previous.player_id, previous.board):
                raise PerceptionError("board or seat changed during recovery")
            if discard:
                if current.context.kind == "DISCARD" or sum(current.hand) >= sum(previous.hand):
                    raise PerceptionError("discard still unresolved")
            elif any(a.offer_id == action.offer_id for a in current.legal_actions if a.offer_id is not None):
                raise PerceptionError("trade still actionable")

        ledger = self.transport.read_ledger()
        deadline = monotonic() + 10
        while discard and ledger.discard and monotonic() < deadline:
            if on_wait:
                on_wait("waiting for discard dialog to clear without repeating input")
            sleep(0.25)
            ledger = self.transport.read_ledger()
        if ledger.offers or ledger.discard or ledger.prompt in ("Select Cards to Discard", "Answer Trade"):
            raise PerceptionError("input still active")
        draft = ledger.composer
        if draft is not None:
            intent = self.intent
            if (
                discard or action.kind != "COUNTER_TRADE" or intent is None or intent.action != action
                or not draft.exact or intent.counter_initial_draft is None
                or counter_contents(draft) != counter_draft(intent.counter_initial_draft, action, intent.clicked)
            ):
                raise PerceptionError("unrelated draft is open")
            self._close_trade_draft(ledger, draft.give, draft.receive, allow_off_turn=True)
        return self.resume_policy(policy, verify_handoff=verify, on_wait=on_wait)

    def resume_advanced_turn(self, policy, previous, *, action=None, on_wait=None):
        can_prove_placement = action is not None and action.kind in (
            "BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD",
        )
        own_offer = (
            action is not None and action.kind == "OFFER_TRADE"
            and previous.context.turn_owner == self.seat
        )
        incoming_reply = (
            action is not None and action.kind in ("ACCEPT_TRADE", "REJECT_TRADE", "COUNTER_TRADE")
            and previous.context.turn_owner != self.seat
        )

        def offer_has_no_live_row(ledger):
            return (
                own_offer and ledger.prompt == "Your Turn"
                and not ledger.offers
                and ledger.hand == previous.hand and ledger.development == previous.development
            )

        def own_turn_after_reply(ledger):
            return (
                incoming_reply and ledger.prompt in ("Roll Dice", "Your Turn")
                and not ledger.offers and ledger.hand is not None
                and any(player.guest and player.color == ledger.turn_color for player in ledger.players)
            )

        def verify(current):
            if (current.player_id, current.board) != (previous.player_id, previous.board):
                raise PerceptionError("the board or seat changed during automatic recovery")
            if can_prove_placement and verifies_commit(previous, action, current):
                return
            if current.context.turn_owner == self.seat and own_turn_after_reply(self._sample[1]):
                return
            if (
                own_offer and offer_has_no_live_row(self._sample[1])
                and self._sample[1].composer is None
                and current.context.turn_owner == self.seat
                and current.buildings == previous.buildings and current.roads == previous.roads
                and current.robber_tile == previous.robber_tile
            ):
                return
            if current.context.kind != "GAME_END" and current.context.turn_owner in (
                previous.context.turn_owner, self.seat,
            ):
                raise PerceptionPending("waiting for an opponent's new turn")

        while True:
            try:
                ledger = self.transport.read_ledger()
                same_turn = _seat_ids(ledger, self.seat)[ledger.turn_color] in (
                    previous.context.turn_owner, self.seat,
                )
                closed_offer = offer_has_no_live_row(ledger)
                if closed_offer and ledger.composer is not None:
                    draft = ledger.composer
                    if draft.exact and (draft.give, draft.receive) in ((ZERO, ZERO), (action.give, action.receive)):
                        self._close_trade_draft(ledger, action.give, action.receive)
                        continue
                    closed_offer = False
                if (
                    ledger.winner_color is None and same_turn
                    and not (can_prove_placement or closed_offer or own_turn_after_reply(ledger))
                ):
                    raise PerceptionPending("waiting for an opponent's new turn")
                return self.resume_policy(
                    policy, verify_handoff=verify, clear_expired_draft=True, on_wait=on_wait,
                )
            except PerceptionPending as error:
                if on_wait is not None:
                    on_wait(str(error))
                sleep(0.25)

    def after_action(self, result):
        super().after_action(result)
        self._reading_trade = False
        if result.action.kind in _TRADE_ACTIONS:
            self._next_read = monotonic()
        else:
            self._schedule_read()

    def _schedule_read(self):
        delay = 0 if self._reading_trade else self.action_pause
        if delay is None:
            delay = self._read_timing.randint(*REGULAR_DELAY_MS) / 1000
        self._next_read = monotonic() + delay

    def pause_action_input(self, action):
        if action.kind in _IMMEDIATE_TRADE_REPLIES:
            return
        if action.kind in _TRADE_ACTIONS:
            delay = INPUT_PAUSE_SECONDS
            if self.intent is not None and self.intent.action == action:
                # Count time spent waiting for the next control toward the gap.
                delay = self._next_trade_input - monotonic()
            if delay > 0:
                sleep(delay)
            return
        self.input_pause()

    def read(self, evidence):
        if (
            self.intent is not None and self.intent.action.kind in ("OFFER_TRADE", "MARITIME_TRADE")
            and self.intent.clicked == 0 and monotonic() < self._trade_composer_ready_at
        ):
            raise PerceptionPending("waiting for the trade composer to settle")
        frame = super().read(evidence)
        if any(stage.index == 0 and stage.control.control.action.kind in _TRADE_ACTIONS
               for stage in frame.stages):
            self._next_read = monotonic()
        return frame

    def click_stage(self, stage):
        super().click_stage(stage)
        kind = stage.control.control.action.kind
        if stage.index == 0 and kind in ("OFFER_TRADE", "MARITIME_TRADE"):
            self._trade_composer_ready_at = monotonic() + _TRADE_COMPOSER_SETTLE_SECONDS
        trading = kind in _TRADE_ACTIONS
        if trading:
            self._next_trade_input = monotonic() + _TRADE_CLICK_GAP_SECONDS
        if trading or self._reading_trade:
            self._reading_trade = trading
            self._schedule_read()

    def resume_policy(self, policy, *, verify_handoff=None, clear_expired_draft=False, on_wait=None):
        deadline = monotonic() + self.transport.timeout_ms / 1000
        dialog_deadline = max(deadline, monotonic() + 60) if clear_expired_draft else deadline
        while True:
            try:
                if verify_handoff is not None:
                    self.transport._check_read()
                    if not self.transport.page.evaluate(INSTALL_RENDER_OBSERVER):
                        raise PerceptionError("the official board renderer is unavailable")
                evidence = self.capture_evidence()
                ledger = self._sample[1]
                if (
                    clear_expired_draft and monotonic() < dialog_deadline
                    and ledger.composer is not None
                    and ledger.composer.exact and not ledger.offers
                    and ledger.card_dialog is None and ledger.robbery is None
                    and (
                        not any((*ledger.composer.give, *ledger.composer.receive))
                        or not any(player.guest and player.color == ledger.turn_color for player in ledger.players)
                    )
                ):
                    self._close_trade_draft(
                        ledger, ledger.composer.give, ledger.composer.receive, allow_off_turn=True,
                    )
                    continue
                if ledger.composer or ledger.card_dialog or ledger.robbery:
                    if monotonic() < dialog_deadline:
                        if on_wait is not None:
                            on_wait(f"waiting for the browser dialog to close during {ledger.prompt!r}")
                        sleep(0.1)
                        continue
                    raise PerceptionPending("waiting for the current browser dialog to close before resuming")
                if any(item["name"] == "bg_button" for item in self._scene):
                    if clear_expired_draft:
                        if monotonic() < dialog_deadline:
                            if on_wait is not None:
                                on_wait("waiting for the selected board preview to clear")
                            sleep(0.1)
                            continue
                        raise PerceptionPending("waiting for the selected board preview to clear")
                    raise PerceptionError("clear the selected board preview before resuming")
                if verify_handoff is not None:
                    if ledger.prompt in BUILD_PROMPTS or (ledger.discard and any(ledger.discard.selected)):
                        if clear_expired_draft:
                            raise PerceptionPending("waiting for the selected build or discard to clear")
                        raise PerceptionError("Finish or clear the selected build or discard before resuming")
                    known_board = self._position.board if self._position is not None else None
                    self._board_position(evidence, known_board)
                    self.intent = self._previous = self.market = None
                    self._offer_status = self._counter_status = self._posted_offer = self._taken_counter = None
                    self._reply_unacknowledged = self._turn_passed = False
                    self.development = DevelopmentTurn()
                    self._reading_trade = False
                    self._version += 1
                if re.fullmatch(r"Place [12] Roads?", ledger.prompt):
                    self._resume_road_building(ledger)
                frame = self.read(evidence)
                break
            except PerceptionPending as error:
                if monotonic() >= deadline:
                    raise
                if on_wait is not None:
                    on_wait(str(error))
                sleep(0.1)
        view = frame.capture.observation
        if verify_handoff is not None:
            verify_handoff(view)
        market = self.with_policy(policy)
        if view.context.turn_owner == self.seat and view.context.kind != "GAME_END":
            if view.context.kind == "PLAY_TURN" and view.context.has_rolled:
                market.skip_offer_turn = view.context.turn_number
            # Read one contiguous window instead of joining receipts across a reload gap.
            events = CanvasReceipts().updated(ledger, _seat_ids(ledger, self.seat), view.context.version)
            self.development.resume(view, events)
        return market

    def handoff_player_names(self):
        if self._previous is None:
            return {}
        ledger = self._previous[0]
        ids = _seat_ids(ledger, self.seat)
        return {ids[player.color]: player.name or player.color.title() for player in ledger.players}

    def _resume_road_building(self, ledger):
        ids = _seat_ids(ledger, self.seat)
        if ids[ledger.turn_color] != self.seat:
            return
        events = CanvasReceipts().updated(ledger, ids, self._version)
        last_roll = next((i for i in reversed(range(len(events))) if events[i].kind == "DICE_ROLL"), None)
        card = next((i for i in reversed(range(len(events))) if events[i].kind == "PLAY_ROAD_BUILDING"), None)
        if last_roll is None or card is None or last_roll >= card or events[card].actor != self.seat:
            raise PerceptionPending("waiting for the free-road card and dice in the visible feed")
        self.development.last_use = "PLAY_ROAD_BUILDING"
        self.development.rolled_before_play = events[last_roll].actor == self.seat

    def capture_evidence(self):
        remaining = self._next_read - monotonic()
        if remaining > 0:
            sleep(remaining)
        try:
            ledger, scene = self.transport.read_attached_frame()
        finally:
            self._schedule_read()
        if scene is None:
            self.pending_reason = "waiting for the attached browser to render the board"
            raise PerceptionPending(self.pending_reason)
        evidence = json.dumps(scene, separators=(",", ":")).encode("utf-8")
        self._scene = scene
        self._sample = evidence, ledger
        if self.replay_archive is not None:
            self.replay_archive.ledger(ledger)
        return evidence

    def _board_position(self, evidence, known_board=None):
        board = read_attached_position(self._scene)
        if known_board is not None and known_board != board.board:
            raise PerceptionError("the attached browser board changed")
        return board

    def _placement_preview(self, evidence, points, pitch):
        return read_attached_confirmation(self._scene, points, pitch)

    def placement_selection_clear(self):
        """Check for any active board selection, even an unrecognized confirmation."""
        return self._scene is not None and not any(
            item["name"] in ("icon_highlight_circle_white", "bg_button") for item in self._scene
        )

    def _observed_robber_tile(self, evidence, pitch):
        return read_attached_position(self._scene).robber_tile
