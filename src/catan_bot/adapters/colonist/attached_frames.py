"""Combine visible renderer metadata and the rendered page for attached play."""

from __future__ import annotations

import json
import re
from random import Random
from time import monotonic, sleep

from ..errors import PerceptionError, PerceptionPending
from .attached_board import (
    DETACH_RENDER_OBSERVER,
    INSTALL_RENDER_OBSERVER,
    read_attached_confirmation,
    read_attached_position,
)
from .canvas_counter import COUNTER, QUICK_TRADE_ACTIONS, counter_edits
from .canvas_development import DevelopmentTurn
from .canvas_opening import OpeningFrames, _seat_ids
from .canvas_turn import BUILD_PROMPTS, CanvasReceipts
from .transitions import verifies_commit

INPUT_DELAY_SEED = 42
REGULAR_DELAY_MS = (250, 500)
TRADE_DELAY_MS = (50, 100)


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
        self._trade_timing = Random(INPUT_DELAY_SEED)
        self._trade_read_delay = None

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

    def resume_advanced_turn(self, policy, previous, *, action=None, on_wait=None):
        can_prove_placement = action is not None and action.kind in (
            "BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD",
        )
        own_offer = (
            action is not None and action.kind == "OFFER_TRADE"
            and previous.context.turn_owner == self.seat
        )

        def offer_has_no_live_row(ledger):
            return (
                own_offer and ledger.prompt == "Your Turn"
                and not ledger.offers
                and ledger.hand == previous.hand and ledger.development == previous.development
            )

        def verify(current):
            if (current.player_id, current.board) != (previous.player_id, previous.board):
                raise PerceptionError("the board or seat changed during automatic recovery")
            if can_prove_placement and verifies_commit(previous, action, current):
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
                    if draft.exact and (draft.give, draft.receive) == (action.give, action.receive):
                        self._close_trade_draft(ledger, action.give, action.receive)
                        continue
                    closed_offer = False
                if (
                    ledger.winner_color is None and same_turn
                    and not (can_prove_placement or closed_offer)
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
        self._trade_read_delay = None
        self._schedule_read()

    def _quick_delay(self):
        return self._trade_timing.randint(*TRADE_DELAY_MS) / 1000

    def _schedule_read(self):
        delay = self._trade_read_delay
        if delay is None:
            delay = self.action_pause
        if delay is None:
            delay = self._read_timing.randint(*REGULAR_DELAY_MS) / 1000
        self._next_read = monotonic() + delay

    def pause_action_input(self, action):
        if action.kind in QUICK_TRADE_ACTIONS:
            sleep(self._quick_delay())
        else:
            self.input_pause()

    def read(self, evidence):
        frame = super().read(evidence)
        if any(stage.index == 0 and stage.control.control.action.kind in QUICK_TRADE_ACTIONS
               for stage in frame.stages):
            self._next_read = min(self._next_read, monotonic() + self._quick_delay())
        return frame

    def _trade_card_count(self, action):
        if action.kind == "OFFER_TRADE":
            return sum(action.give) + sum(action.receive)
        intent = self.intent
        if (
            action.kind == COUNTER and intent is not None and intent.action == action
            and intent.counter_initial_draft is not None and self._counter_status != "counter_cancel"
        ):
            return len(counter_edits(intent.counter_initial_draft, action))
        return 0

    def should_pause_stage(self, stage):
        return not 2 <= stage.index <= self._trade_card_count(stage.control.control.action)

    def click_stage(self, stage):
        super().click_stage(stage)
        action = stage.control.control.action
        if action.kind in QUICK_TRADE_ACTIONS or 1 <= stage.index < self._trade_card_count(action):
            # Keep reading quickly while each reply control or receipt is being verified.
            self._trade_read_delay = self._quick_delay()
            self._schedule_read()
        elif self._trade_read_delay is not None:
            self._trade_read_delay = None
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
                    self._trade_read_delay = None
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
            # An attached tab cannot establish how many offers or cards the
            # previous watcher used during this turn. Reset on the next round.
            if view.context.kind == "PLAY_TURN" and view.context.has_rolled:
                market.skip_offer_turn = view.context.turn_number
            self.development.fresh = view.development
            self.development.last_change = view.context.version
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
