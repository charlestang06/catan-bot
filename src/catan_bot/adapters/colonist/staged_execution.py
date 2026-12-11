"""Bounded, explicitly authorized execution of verified browser gestures.

The injected reader vouches for the current browser evidence and UI coordinates.
Retries are limited to reselecting an opening target or reopening a build tool.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, fields, replace
from functools import partial
from itertools import chain, repeat
from math import isfinite
from numbers import Real
from typing import Protocol

from ...contracts import Action, DecisionContext, Observation
from ...trades import validate_trade_offer
from ..calibration import Point, ScreenCalibration
from ..capture import CaptureObservation
from ..errors import InputNotDispatched, PerceptionError, PerceptionPending
from ..observation_io import _validate_board, observation_to_dict, view_from_dict
from .canvas_counter import COUNTER, QUICK_TRADE_ACTIONS, TAKE_COUNTER, verify_counter_choice
from .decision import policy_observation
from .execution import BrowserTransport, _expected_transition
from .transitions import COMMIT_ACTIONS, verifies_commit
from .ui import (
    UIControl,
    UIExecutionResult,
    UIState,
    _action,
    _immutable,
    _integer,
    validate_acknowledgement,
    validate_confirmation,
    validate_trade_finalization,
    validate_trade_response,
)

PRE_INPUT_STALE = "game or exact UI evidence changed while the policy was deciding"
_OPENING_PHASES = ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD")
_PLACEMENT_RETRY_DELAYS = (1.0, 2.0, 4.0)
_TRADE_HANDOFF_SECONDS = 3.0


def _point(value: object) -> Point:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or len(value) != 2
        or any(
            isinstance(n, bool) or not isinstance(n, Real) or not isfinite(n) or n < 0
            for n in value
        )
    ):
        raise ValueError("coordinates must be two finite nonnegative real numbers")
    return float(value[0]), float(value[1])


@dataclass(frozen=True)
class LocatedUIControl:
    control: UIControl
    point: Point

    def __post_init__(self):
        if type(self.control) is not UIControl:
            raise TypeError("located control must contain a UIControl")
        _immutable(self.control)
        object.__setattr__(self, "point", _point(self.point))


@dataclass(frozen=True)
class ActionStage:
    """A verified next gesture for one exact action at this UI revision."""

    control: LocatedUIControl
    index: int = 0
    drag_to: Point | None = None

    def __post_init__(self):
        if type(self.control) is not LocatedUIControl:
            raise TypeError("action stage requires a located control")
        _integer(self.index, "action stage index")
        if (self.control.control.gesture == "drag") != (self.drag_to is not None):
            raise ValueError("drag stages require an exact destination")
        if self.drag_to is not None:
            object.__setattr__(self, "drag_to", _point(self.drag_to))


@dataclass(frozen=True)
class StagedCapture:
    capture: CaptureObservation
    ui: UIState
    controls: tuple[LocatedUIControl, ...] = ()
    stages: tuple[ActionStage, ...] = ()
    bank_visible: bool = True
    deck_visible: bool = True

    def __post_init__(self):
        if type(self.capture) is not CaptureObservation or type(self.ui) is not UIState:
            raise TypeError("capture and UIState records are required")
        if type(self.bank_visible) is not bool or type(self.deck_visible) is not bool:
            raise TypeError("stock visibility flags must be booleans")
        _immutable(self.capture)
        _immutable(self.ui)
        if not isinstance(self.controls, Sequence) or isinstance(self.controls, (str, bytes)):
            raise TypeError("controls must be a sequence of located controls")
        controls = tuple(self.controls)
        if any(type(item) is not LocatedUIControl for item in controls):
            raise TypeError("controls must contain LocatedUIControl records")
        if len({item.control.control_id for item in controls}) != len(controls):
            raise ValueError("duplicate located control identities")
        if any(item.control.revision != self.ui.revision for item in controls):
            raise ValueError("located controls must match the UI revision")
        version = self.capture.observation.context.version
        _integer(version, "observation version")
        if self.ui.observation_version != version:
            raise ValueError("UI version must match the game observation")
        object.__setattr__(self, "controls", controls)
        if not isinstance(self.stages, Sequence) or isinstance(self.stages, (str, bytes)):
            raise TypeError("action stages must be a sequence")
        stages = tuple(self.stages)
        if any(type(item) is not ActionStage for item in stages):
            raise TypeError("action stages must contain ActionStage records")
        actions = tuple(item.control.control.action for item in stages)
        if len(set(actions)) != len(stages):
            raise ValueError("only one next gesture is allowed per exact action")
        if any(item.control.control.revision != self.ui.revision for item in stages):
            raise ValueError("action stages must match the UI revision")
        object.__setattr__(self, "stages", stages)


class StagedCaptureReader(Protocol):
    def read(self, screenshot: bytes) -> StagedCapture: ...


class BrowserPolicy(Protocol):
    def act(self, view: Observation) -> Action: ...


class DragBrowserTransport(BrowserTransport, Protocol):
    def drag(
        self,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
        *,
        steps: int = 10,
    ) -> None: ...


class StagedBrowserAdapter:
    """Execute policy actions against reader-verified browser stages."""

    def __init__(
        self,
        *,
        calibration: ScreenCalibration,
        transport: BrowserTransport,
        reader: StagedCaptureReader,
        enabled: bool = False,
        authorized: bool = False,
        min_confidence: float = 0.95,
        max_captures: int = 8,
        action_timeout: float | None = None,
        persistent_actions: bool = False,
        handoff_after: float | None = None,
        progress_timeout: float | None = None,
        on_wait=None,
        replay_archive=None,
        on_frame=None,
        poll_interval: float = 0.05,
        wait: Callable[[float], None] = time.sleep,
    ):
        if type(calibration) is not ScreenCalibration:
            raise TypeError("calibration must be a ScreenCalibration")
        if type(enabled) is not bool or type(authorized) is not bool:
            raise TypeError("enablement and authorization must be booleans")
        if type(max_captures) is not int or max_captures < 1:
            raise ValueError("max_captures must be a positive integer")
        if type(persistent_actions) is not bool:
            raise TypeError("persistent_actions must be a boolean")
        for name, timeout in (
            ("handoff_after", handoff_after),
            ("action_timeout", action_timeout),
            ("progress_timeout", progress_timeout),
        ):
            if timeout is not None and (
                isinstance(timeout, bool) or not isinstance(timeout, Real)
                or not isfinite(timeout) or timeout <= 0
            ):
                raise ValueError(f"{name} must be finite and positive")
        for name, number in (("min_confidence", min_confidence), ("poll_interval", poll_interval)):
            if (
                isinstance(number, bool)
                or not isinstance(number, Real)
                or not isfinite(number)
                or not 0 <= number <= 1
            ):
                raise ValueError(f"{name} must be finite and between zero and one")
        if not callable(wait):
            raise TypeError("wait must be callable")
        capture_evidence = getattr(transport, "capture_evidence", None)
        if capture_evidence is None:
            capture_evidence = getattr(transport, "screenshot", None)
        if (
            not callable(getattr(reader, "read", None))
            or not callable(getattr(transport, "click", None))
            or not callable(capture_evidence)
        ):
            raise TypeError("reader and transport must implement the staged boundary")
        self.calibration, self.transport, self.reader = calibration, transport, reader
        self._capture_evidence = capture_evidence
        self.enabled, self.authorized = enabled, authorized
        self.min_confidence, self.max_captures = min_confidence, max_captures
        self.action_timeout = action_timeout
        self.persistent_actions = persistent_actions
        self.handoff_after = handoff_after
        self.progress_timeout = progress_timeout
        self.on_wait = on_wait
        self.poll_interval, self.wait = poll_interval, wait
        self.needs_review = False
        self.replay_archive = replay_archive
        self.on_frame = on_frame
        self.last_replay_evidence = None

    def _read(self) -> StagedCapture:
        evidence = self._capture_evidence()
        if type(evidence) is not bytes:
            raise PerceptionError("transport must supply capture evidence bytes")
        if self.replay_archive is not None:
            self.last_replay_evidence = evidence
        frame = self.reader.read(evidence)
        if type(frame) is not StagedCapture:
            raise PerceptionError("reader must return a complete StagedCapture")
        # Revalidate the immutable public boundary, including detached coordinates.
        StagedCapture(frame.capture, frame.ui, frame.controls, frame.stages)
        capture = frame.capture
        if (
            type(capture.verified) is not bool
            or not capture.verified
            or type(capture.stable) is not bool
            or isinstance(capture.confidence, bool)
            or not isinstance(capture.confidence, Real)
            or not isfinite(capture.confidence)
            or not self.min_confidence <= capture.confidence <= 1
        ):
            raise PerceptionError("capture must be verified and confident")
        if capture.screenshot_sha256 is not None and (
            capture.screenshot_sha256 != hashlib.sha256(evidence).hexdigest()
        ):
            raise PerceptionError("screenshot digest does not match the complete evidence")
        observation = capture.observation
        _validate_board(observation.board)
        view_from_dict(observation_to_dict(observation))
        if frame.ui.phase != observation.context.kind:
            raise PerceptionError("UI phase does not match the game observation")
        if self.replay_archive is not None:
            self.replay_archive.frame(frame)
        if self.on_frame is not None:
            self.on_frame(frame)
        return frame

    def observe(self) -> StagedCapture:
        """Read a stable verified frame, including while waiting for another seat."""
        frame = self._read()
        if not frame.capture.stable:
            raise PerceptionError("observation must be stable")
        return frame

    @staticmethod
    def _control_point(frame: StagedCapture, control: UIControl) -> Point:
        matches = tuple(item.point for item in frame.controls if item.control == control)
        if len(matches) != 1:
            raise PerceptionError("exact current control has no unambiguous located binding")
        return matches[0]

    @staticmethod
    def _placement_stage(
        frame: StagedCapture, action: Action, *, completed: bool = False
    ) -> UIControl | None:
        modes = (frame.capture.target_mode, frame.ui.active_tool)
        cleared = (
            completed
            and modes == (None, None)
            and frame.ui.selected_action is None
            and frame.ui.confirmation is None
        )
        if modes != (action.kind, action.kind) and not cleared:
            raise PerceptionError("placement requires verified active target mode and tool")
        if frame.ui.selected_action not in (None, action) or frame.ui.trade_rows:
            raise PerceptionError("incompatible placement selection or trade dialog")
        if frame.ui.confirmation is not None:
            if frame.ui.dialog_stage not in (None, "confirmation"):
                raise PerceptionError("incompatible placement dialog")
            return validate_confirmation(frame.ui, action, expected_revision=frame.ui.revision)
        if frame.ui.dialog_stage is not None:
            raise PerceptionError("unexpected placement dialog")
        return None

    @staticmethod
    def _activation_stage(frame: StagedCapture, action: Action) -> bool:
        """Validate only the inactive/active states of this focused build drag."""
        if (
            frame.ui.selected_action != action
            or frame.ui.confirmation is not None
            or frame.ui.dialog_stage is not None
            or frame.ui.trade_rows
        ):
            raise PerceptionError("drag activation changed the exact selection or dialog")
        modes = (frame.capture.target_mode, frame.ui.active_tool)
        if modes not in ((None, None), (action.kind, action.kind)):
            raise PerceptionError("drag activation has incompatible target mode or tool")
        return modes == (action.kind, action.kind)

    def play_placement(self, policy: BrowserPolicy) -> UIExecutionResult:
        """Choose and execute one placement from newly verified browser evidence."""
        if not (self.enabled and self.authorized):
            raise PermissionError("browser execution requires enablement and authorization")
        if self.needs_review:
            raise PerceptionError("previous ambiguous execution requires manual review")

        frame = self.observe()
        observation = frame.capture.observation
        if observation.context.actor != observation.player_id:
            raise PerceptionError("placement policy requires a stable observation for its own seat")
        action = policy.act(observation)
        _action(action)
        if (
            action.kind not in ("BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD")
            or action not in observation.legal_actions
        ):
            raise PerceptionError("policy must select a legal placement")

        return self.execute(observation, action, expected_revision=frame.ui.revision)

    def play_action(self, policy: BrowserPolicy) -> UIExecutionResult:
        """Play a single action using the next gesture verified in each fresh frame."""
        if not (self.enabled and self.authorized):
            raise PermissionError("browser execution requires enablement and authorization")
        if self.needs_review:
            raise PerceptionError("previous ambiguous execution requires manual review")
        frame = self.observe()
        observation = frame.capture.observation
        if (
            type(observation.context.actor) is not int
            or type(observation.player_id) is not int
        ):
            raise PerceptionError("policy requires an observation for its own seat")
        if observation.context.actor != observation.player_id:
            raise PerceptionPending("the turn changed before policy input")
        playable = policy_observation(observation)
        if not playable.legal_actions:
            raise PerceptionPending("current observation has no decision")
        action = policy.act(playable)
        _action(action)
        if action not in playable.legal_actions:
            raise PerceptionError("policy must select a legal action")
        stages = tuple(stage for stage in frame.stages if stage.control.control.action == action)
        if (frame.stages or self.persistent_actions) and (not stages or stages[0].index != 0):
            raise PerceptionPending("waiting for a fresh first control for the selected action")
        if not stages:
            row_id = None
            if action.kind == "ACCEPT_TRADE":
                rows = tuple(row for row in frame.ui.trade_rows if row.offer_id == action.offer_id)
                if len(rows) == 1:
                    row_id = rows[0].row_id
            return self.execute(
                observation, action, expected_revision=frame.ui.revision, row_id=row_id
            )
        if action.kind not in COMMIT_ACTIONS | {"OFFER_TRADE", COUNTER, TAKE_COUNTER}:
            raise PerceptionError(f"no commitment check for {action.kind}")
        return self._execute_stages(frame, action, stages[0])

    @staticmethod
    def _stage_payload(frame: StagedCapture) -> tuple:
        return (
            frame.capture.observation, frame.capture.target_mode, frame.ui,
            frame.controls, frame.stages, frame.bank_visible, frame.deck_visible,
        )

    def _execute_stages(
        self, start: StagedCapture, action: Action, first_stage: ActionStage,
    ) -> UIExecutionResult:
        observation = start.capture.observation
        actor = observation.player_id
        counter_row = None
        if action.kind == COUNTER:
            counter_row = next((row for row in start.ui.trade_rows if row.row_id == action.offer_id), None)
        revision = start.ui.revision
        index = 0
        gesture_revision = revision
        previous = start
        remaining = self.max_captures
        deadline = (
            None if self.persistent_actions or self.action_timeout is None
            else time.monotonic() + self.action_timeout
        )
        handoff_after = self.handoff_after
        if handoff_after is not None and action.kind in QUICK_TRADE_ACTIONS:
            handoff_after = min(handoff_after, _TRADE_HANDOFF_SECONDS)
        progress_limit = min(
            (limit for limit in (handoff_after, self.progress_timeout) if limit is not None),
            default=None,
        )
        progress_deadline = None if progress_limit is None else time.monotonic() + progress_limit
        furthest_gesture = -1
        input_pause = getattr(self.transport, "input_pause", None)
        pause_action = getattr(self.transport, "pause_action_input", None)
        if input_pause is not None and callable(pause_action):
            input_pause = partial(pause_action, action)
        should_pause_stage = getattr(self.transport, "should_pause_stage", None)
        placement_selection_clear = getattr(self.reader, "placement_selection_clear", None)
        opening = observation.context.kind in _OPENING_PHASES
        building_tool = (
            observation.context.kind == "PLAY_TURN"
            and action.kind in ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY")
            and not observation.context.free_roads
        )
        paced_stage = None
        retry_delays = (
            chain(_PLACEMENT_RETRY_DELAYS, repeat(_PLACEMENT_RETRY_DELAYS[-1]))
            if self.persistent_actions else iter(_PLACEMENT_RETRY_DELAYS)
        )
        retry_at = None
        clear_frames = 0
        retry_candidate = None
        paced_retry = False

        def progress_expired() -> bool:
            return progress_deadline is not None and time.monotonic() >= progress_deadline

        def can_capture() -> bool:
            return not progress_expired() and (self.persistent_actions or bool(
                remaining and (deadline is None or time.monotonic() < deadline)
            ))

        def capture_next() -> StagedCapture:
            nonlocal remaining
            if not self.persistent_actions:
                remaining -= 1
            return self._read()

        def gesture(current: StagedCapture, stage: ActionStage, expected_index: int) -> bool:
            nonlocal progress_deadline, furthest_gesture
            if not can_capture():
                if progress_expired():
                    raise TimeoutError("waiting too long for the next verified action step")
                raise PerceptionError("no capture remaining to verify another gesture")
            control = stage.control.control
            if (
                stage.index != expected_index
                or current.ui.selected_action not in (None, action)
                or (expected_index and current.ui.selected_action is None)
            ):
                raise PerceptionError("gesture is not bound to the next exact action stage")
            if action.kind == "FINALIZE_TRADE":
                expected = validate_trade_finalization(
                    current.ui, action, row_id=control.row_id,
                    expected_revision=current.ui.revision, player_id=actor,
                )
                if control != expected or any(
                    n < g for n, g in zip(observation.hand, action.give)
                ):
                    raise PerceptionError("trade finalization lacks exact control or funding")
            if action.kind in ("ACCEPT_TRADE", "REJECT_TRADE"):
                if observation.context.kind != "TRADE_RESPONSE":
                    raise PerceptionError("trade response requires the current offer context")
                expected = validate_trade_response(
                    current.ui, action, observation.context.offer, row_id=control.row_id,
                    expected_revision=current.ui.revision, player_id=actor,
                )
                if control != expected or (
                    action.kind == "ACCEPT_TRADE"
                    and not validate_trade_offer(
                        observation.context.offer, observation, observation.context,
                    )
                ):
                    raise PerceptionError("trade response lacks exact control or funding")
                row = next(row for row in current.ui.trade_rows if row.row_id == control.row_id)
                if any(marker.player_id == actor for marker in row.responses):
                    raise PerceptionError("acting recipient already has a response marker")
            if action.kind == "OFFER_TRADE" and (
                action != Action("OFFER_TRADE", give=action.give, receive=action.receive)
                or not any(action.give) or not any(action.receive)
                or any(g and r for g, r in zip(action.give, action.receive))
                or any(n < g for n, g in zip(observation.hand, action.give))
            ):
                raise PerceptionError("offer must be a funded broadcast with exact terms")
            if action.kind == COUNTER:
                if counter_row is None or not verify_counter_choice(observation, action, row=counter_row):
                    raise PerceptionError("counter lacks the original offer or exact funding")
                row = next(
                    (row for row in current.ui.trade_rows if row.row_id == control.row_id), None
                )
                cancelling = current.ui.dialog_stage == "counter_cancel"
                exact_parent = row is not None and (
                    row.revision == current.ui.revision
                    and all(
                        getattr(row, field) == getattr(counter_row, field)
                        for field in ("offer_id", "proposer", "recipient", "give", "receive", "give_any", "receive_any")
                    )
                    and row.proposer == action.partner
                    and (observation.context.offer is None or (
                        not (row.give_any or row.receive_any)
                        and (row.give, row.receive) == (
                            observation.context.offer.give, observation.context.offer.receive,
                        )
                    ))
                )
                bound = expected_index > 0 and row is None if cancelling else exact_parent
                if control.row_id != action.offer_id or not bound:
                    raise PerceptionError("counter lacks the original offer or exact funding")
            if action.kind == TAKE_COUNTER:
                row = next(
                    (row for row in current.ui.trade_rows if row.row_id == control.row_id), None
                )
                if (
                    expected_index or row is None or control not in row.controls or row.offer_id != action.offer_id
                    or row.revision != current.ui.revision
                    or row.proposer != action.partner or row.proposer == actor
                    or control.partner != action.partner
                    or row.parent_offer_id == row.offer_id
                    or (row.receive, row.give) != (action.give, action.receive)
                    or not any(
                        parent.offer_id == row.parent_offer_id and parent.proposer == actor
                        and parent.revision == current.ui.revision
                        for parent in current.ui.trade_rows
                    )
                    or any(n < g for n, g in zip(observation.hand, action.give, strict=True))
                ):
                    raise PerceptionError("counter acceptance lacks its exact price, parent, or funding")
            previously_dispatched = self.needs_review
            if self.replay_archive is not None:
                self.replay_archive.record("input_attempt", {"stage": asdict(stage), "revision": current.ui.revision})
            try:
                if stage.drag_to is None:
                    self.needs_review = True
                    click_stage = getattr(self.transport, "click_stage", None)
                    if callable(click_stage):
                        click_stage(stage)
                    else:
                        self.transport.click(*stage.control.point)
                else:
                    drag_stage = getattr(self.transport, "drag_stage", None)
                    drag = getattr(self.transport, "drag", None)
                    if not (callable(drag_stage) or callable(drag)):
                        raise PerceptionError("transport does not support the verified drag stage")
                    self.needs_review = True
                    if callable(drag_stage):
                        drag_stage(stage)
                    else:
                        drag(*stage.control.point, *stage.drag_to)
            except InputNotDispatched:
                self.needs_review = previously_dispatched
                if self.replay_archive is not None:
                    self.replay_archive.record("input_not_dispatched", {"control_id": control.control_id})
                return False
            if self.replay_archive is not None:
                self.replay_archive.record("input_dispatched", {"control_id": control.control_id})
            if progress_limit is not None and expected_index > furthest_gesture:
                furthest_gesture = expected_index
                progress_deadline = time.monotonic() + progress_limit
            return True

        try:
            if input_pause is not None:
                input_pause()
            while can_capture():
                try:
                    current = capture_next()
                except PerceptionPending:
                    if not self.persistent_actions:
                        raise
                    self.wait(self.poll_interval)
                    continue
                if self.persistent_actions:
                    if not current.capture.stable:
                        self.wait(self.poll_interval)
                        continue
                    if current.capture.observation != observation:
                        break
                    available = next((
                        candidate for candidate in current.stages
                        if candidate.index == 0 and candidate.control.control.action == action
                    ), None)
                    if available is None or current.ui.selected_action not in (None, action):
                        self.wait(self.poll_interval)
                        continue
                else:
                    if not current.capture.stable or self._stage_payload(current) != self._stage_payload(start):
                        break
                    available = first_stage
                if gesture(current, available, index):
                    first_stage = available
                    start = previous = current
                    revision = gesture_revision = current.ui.revision
                    index += 1
                    break
                self.wait(self.poll_interval)
            if not index:
                if progress_expired():
                    raise TimeoutError("waiting too long for the first verified control")
                return UIExecutionResult(
                    "blocked", action, observation.context.version, revision,
                    reason=PRE_INPUT_STALE,
                )
            if (
                (opening or building_tool)
                and first_stage.control.control.gesture == "click"
                and callable(placement_selection_clear)
            ):
                retry_at = time.monotonic() + next(retry_delays)
            last_pending = None
            reread_opening_road = False
            while can_capture():
                try:
                    current = capture_next()
                except PerceptionPending as error:
                    last_pending = error
                    if self.on_wait is not None:
                        self.on_wait("verifying_action", action.kind, str(error))
                    clear_frames = 0
                    paced_retry = False
                    self.wait(self.poll_interval)
                    continue
                last_pending = None
                revision = current.ui.revision
                game = current.capture.observation
                if (
                    game.player_id != actor or game.board != observation.board
                    or game.rules != observation.rules
                    or game.context.version < previous.capture.observation.context.version
                    or revision < previous.ui.revision
                    or (
                        revision == previous.ui.revision
                        and self._stage_payload(current) != self._stage_payload(previous)
                    )
                ):
                    raise PerceptionError("game identity or UI revision is inconsistent")
                availability = {}
                if not (start.bank_visible and current.bank_visible):
                    availability["bank"] = None
                if not (start.deck_visible and current.deck_visible):
                    availability["development_cards_remaining"] = None
                # Hidden stock estimates can change while a menu is still open.
                # Only visible stock can establish that the game position changed.
                before_evidence = replace(observation, **availability)
                current_evidence = replace(game, **availability)
                same_evidence = current_evidence == before_evidence
                committed = verifies_commit(before_evidence, action, current_evidence, counter_row=counter_row)
                # The destination can commit before the victim dialog resolves.
                robber_wait = (
                    action.kind == "MOVE_ROBBER" and action.partner is not None
                    and game.robber_tile == action.target and game.hand == observation.hand
                    and game.context.actor == actor and game.context.kind == "MOVE_ROBBER"
                    and game.buildings == observation.buildings and game.roads == observation.roads
                    and game.context.turn_number == observation.context.turn_number
                )
                # The public feed can advance while an input is still settling.
                # It does not prove a commitment or authorize another gesture.
                same_position = replace(current_evidence, events=observation.events) == before_evidence
                submitted_offer = (
                    action.kind == "OFFER_TRADE"
                    and index > sum(action.give) + sum(action.receive) + 1
                )
                offer_controls_changed = (
                    submitted_offer
                    and game.context.turn_owner == observation.context.turn_owner
                    and game.context.actor == observation.context.actor
                    and replace(
                        current_evidence, events=observation.events, legal_actions=observation.legal_actions,
                        context=observation.context,
                    ) == before_evidence
                )
                if not (same_position or committed or robber_wait or offer_controls_changed):
                    if (
                        self.persistent_actions and opening and action.kind == "BUILD_ROAD" and index == 2
                        and not reread_opening_road and revision > gesture_revision
                        and game.context.kind == "BUILD_INITIAL_SETTLEMENT"
                        and game.buildings == observation.buildings and current.ui.selected_action is None
                        and set(observation.roads) <= set(game.roads)
                        and len(game.roads) == len(observation.roads) + 1
                        and any(road.owner == actor and road not in observation.roads for road in game.roads)
                    ):
                        # The renderer can briefly place the new road on a neighboring edge.
                        # Recheck the exact target before treating the handoff as ambiguous.
                        reread_opening_road = True
                        previous = current
                        self.wait(self.poll_interval)
                        continue
                    changed = [
                        field.name for field in fields(Observation)
                        if getattr(current_evidence, field.name) != getattr(before_evidence, field.name)
                    ]
                    if "context" in changed:
                        changed.extend(
                            f"context.{field.name}" for field in fields(DecisionContext)
                            if getattr(game.context, field.name) != getattr(observation.context, field.name)
                        )
                    placement = ""
                    if action.kind in ("BUILD_SETTLEMENT", "BUILD_CITY"):
                        added = sorted(
                            piece.vertex for piece in set(game.buildings) - set(observation.buildings)
                            if piece.owner == actor
                        )
                        placement = f"; expected vertex {action.target}, observed own vertices {added}"
                    raise PerceptionError(
                        f"game changed without the expected action evidence after {index} gestures "
                        f"({', '.join(changed)}){placement}"
                    )
                next_stage = next((
                    candidate for candidate in current.stages
                    if candidate.control.control.action == action
                ), None)
                if retry_at is not None:
                    clear_placement_stage = (
                        current.capture.stable
                        and (same_evidence or (opening and same_position))
                        and current.ui.selected_action is None
                        and current.ui.dialog_stage is None
                        and next_stage is not None
                        and next_stage.index == 0
                        and next_stage.control.control.gesture == "click"
                        and placement_selection_clear()
                    )
                    if not clear_placement_stage or next_stage != retry_candidate:
                        retry_candidate = next_stage if clear_placement_stage else None
                        clear_frames = 0
                        paced_retry = False
                    if clear_placement_stage:
                        clear_frames += 1
                        if clear_frames >= 2 and can_capture() and time.monotonic() >= retry_at:
                            if input_pause is not None and not paced_retry:
                                input_pause()
                                paced_retry = True
                                previous = current
                                continue
                            if gesture(current, next_stage, 0):
                                delay = next(retry_delays, None)
                                retry_at = None if delay is None else time.monotonic() + delay
                                gesture_revision = revision
                                paced_stage = None
                                clear_frames = 0
                                paced_retry = False
                if current.capture.stable and revision > gesture_revision:
                    if action.kind == "END_TURN" and index == 1 and current.ui.dialog_stage == "turn_passed":
                        self.needs_review = False
                        return UIExecutionResult(
                            "pending", action, observation.context.version, revision,
                            evidence=("opponent's turn became visible",),
                            reason="Turn advanced while the board was obscured",
                        )
                    if action.kind == COUNTER and current.ui.dialog_stage in (
                        "counter_posted", "counter_row_visible", "counter_expired", "counter_unacknowledged"
                    ):
                        stage = current.ui.dialog_stage
                        reason = {
                            "counter_posted": None,
                            "counter_row_visible": None,
                            "counter_expired": "original offer expired without a verified counteroffer",
                            "counter_unacknowledged": "Counteroffer acknowledgement did not appear",
                        }[stage]
                        evidence = {
                            "counter_posted": ("verified directed counteroffer receipt",),
                            "counter_row_visible": ("visible revised row matches the submitted counteroffer",),
                            "counter_expired": (reason,),
                            "counter_unacknowledged": (),
                        }[stage]
                        self.needs_review = False
                        return UIExecutionResult(
                            "pending", action, observation.context.version, revision,
                            evidence=evidence,
                            reason=reason,
                        )
                    if committed:
                        result = UIExecutionResult(
                            "committed", action, observation.context.version, revision,
                            observation=game, evidence=(f"verified {action.kind} commitment",),
                        )
                        self.needs_review = False
                        return result
                    if action.kind == "OFFER_TRADE":
                        if index > sum(action.give) + sum(action.receive) + 1 and (
                            current.ui.dialog_stage in ("offer_refused", "offer_unacknowledged", "offer_closed")
                            and not current.ui.trade_rows
                        ):
                            reason = {
                                "offer_refused": "No one has wanted resource",
                                "offer_unacknowledged": "No posting acknowledgement appeared for the prepared offer",
                                "offer_closed": "The posted offer closed without a visible settlement",
                            }[current.ui.dialog_stage]
                            self.needs_review = False
                            return UIExecutionResult(
                                "pending", action, observation.context.version, revision,
                                evidence=(reason,),
                                reason=reason,
                            )
                        old_ids = {row.offer_id for row in start.ui.trade_rows}
                        old_rows = {row.row_id for row in start.ui.trade_rows}
                        matching = tuple(
                            row for row in current.ui.trade_rows
                            if row.proposer == actor and row.offer_id not in old_ids
                            and row.row_id not in old_rows
                            and not (row.give_any or row.receive_any)
                            and row.give == action.give and row.receive == action.receive
                            and row.revision == revision
                        )
                        if len(matching) == 1:
                            result = UIExecutionResult(
                                "pending", action, observation.context.version, revision,
                                evidence=(f"visible offer {matching[0].offer_id}",),
                            )
                            self.needs_review = False
                            return result
                        if len(matching) > 1:
                            raise PerceptionError("offer submission produced ambiguous rows")
                    if action.kind in ("ACCEPT_TRADE", "REJECT_TRADE") and same_evidence:
                        row = next((
                            item for item in current.ui.trade_rows
                            if item.row_id == first_stage.control.control.row_id
                        ), None)
                        status = "willing" if action.kind == "ACCEPT_TRADE" else "rejected"
                        original = next(
                            item for item in start.ui.trade_rows
                            if item.row_id == first_stage.control.control.row_id
                        )
                        if row is not None and any(
                            getattr(row, field) != getattr(original, field)
                            for field in ("offer_id", "proposer", "recipient", "give", "receive", "give_any", "receive_any")
                        ):
                            raise PerceptionError("the answered offer changed identity or terms")
                        marker = row is not None and any(
                            own.player_id == actor and own.status == status for own in row.responses
                        )
                        closed = row is None and current.ui.dialog_stage == "response_closed"
                        evidence = ()
                        reason = None
                        if marker:
                            evidence = ("visible reply marker",)
                        elif closed:
                            evidence = ("offer panel closed",)
                        elif row is not None and action.kind == "ACCEPT_TRADE":
                            if current.ui.dialog_stage == "accept_control_cleared":
                                evidence = ("accept control cleared on the same offer",)
                        elif row is not None and action.kind == "REJECT_TRADE":
                            if current.ui.dialog_stage == "reject_control_cleared":
                                evidence = ("reject control cleared on the same offer",)
                            elif current.ui.dialog_stage == "response_unacknowledged":
                                reason = "Rejection acknowledgement did not appear"
                        if evidence or reason is not None:
                            self.needs_review = False
                            return UIExecutionResult(
                                "pending", action, observation.context.version, revision,
                                evidence=evidence, reason=reason,
                            )
                    # A freshly attached renderer can still be displaying the
                    # previous frame while the site prepares the next control.
                    # Advance only to the next verified gesture.
                    if next_stage is not None and next_stage.index >= index:
                        pace_stage = should_pause_stage is None or should_pause_stage(next_stage)
                        if (
                            input_pause is not None and paced_stage != next_stage.index and pace_stage
                        ):
                            input_pause()
                            paced_stage = next_stage.index
                            previous = current
                            continue
                        if gesture(current, next_stage, index):
                            index += 1
                            gesture_revision = revision
                            paced_stage = None
                            retry_at = None
                            if not pace_stage:
                                previous = current
                                continue
                    else:
                        paced_stage = None
                previous = current
                if can_capture():
                    if self.on_wait is not None:
                        self.on_wait("verifying_action", action.kind, "waiting for a verified action result")
                    self.wait(self.poll_interval)
            if progress_expired():
                stop = "waiting too long for the next action step or confirmation"
            else:
                stop = "action verification timed out" if remaining else "capture budget exhausted"
            if last_pending is not None:
                raise PerceptionError(f"{stop}: {last_pending}") from last_pending
            raise PerceptionError(f"{stop} without verified outcome")
        except Exception as error:
            # Once a gesture may have run, preserve the review lock.
            if isinstance(error, PerceptionPending) and not self.needs_review:
                raise
            return UIExecutionResult(
                "ambiguous" if self.needs_review else "blocked",
                action, observation.context.version, revision,
                reason=f"{type(error).__name__}: {error}",
            )

    def execute(
        self,
        observation: Observation,
        action: Action,
        *,
        expected_revision: int,
        row_id: str | None = None,
    ) -> UIExecutionResult:
        # Invalid arguments must not be wrapped into a result containing an invalid Action.
        if type(observation) is not Observation:
            raise TypeError("observation must be an Observation")
        if type(observation.context) is not DecisionContext:
            raise TypeError("observation context must be a DecisionContext")
        _immutable(observation)
        _integer(observation.context.version, "observation version")
        _action(action)
        _integer(expected_revision, "expected_revision")
        if row_id is not None and (not isinstance(row_id, str) or not row_id.strip()):
            raise ValueError("row_id must be a nonempty string or None")
        if not (self.enabled and self.authorized):
            raise PermissionError("browser execution requires enablement and authorization")

        latest_revision = expected_revision

        def failure(reason: str) -> UIExecutionResult:
            return UIExecutionResult(
                "ambiguous" if self.needs_review else "blocked",
                action,
                observation.context.version,
                latest_revision,
                reason=reason,
            )

        if self.needs_review:
            return UIExecutionResult(
                "blocked",
                action,
                observation.context.version,
                expected_revision,
                reason="previous ambiguous execution requires manual review",
            )
        placement = action.kind in ("BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD")
        incoming = action.kind == "ACCEPT_TRADE"
        if not (
            (
                placement
                and action.target is not None
                and action == Action(action.kind, target=action.target)
                and row_id is None
            )
            or (
                incoming
                and action.offer_id is not None
                and action == Action("ACCEPT_TRADE", offer_id=action.offer_id)
            )
        ):
            return failure("unsupported action kind or noncanonical shape")

        captures = 0

        def read() -> StagedCapture:
            nonlocal captures, latest_revision
            if captures >= self.max_captures:
                raise PerceptionError("capture budget exhausted")
            captures += 1
            frame = self._read()
            latest_revision = frame.ui.revision
            return frame

        def click(point: Point) -> None:
            if captures >= self.max_captures:
                raise PerceptionError("no capture remaining to verify another gesture")
            self.needs_review = True
            self.transport.click(*point)

        def progress(previous: StagedCapture, current: StagedCapture) -> tuple:
            game = current.capture.observation
            if (
                game.player_id != observation.player_id
                or game.board != observation.board
                or game.rules != observation.rules
                or game.context.version < previous.capture.observation.context.version
                or current.ui.revision < previous.ui.revision
            ):
                raise PerceptionError(
                    "post-input identity, board, rules, or revision changed unexpectedly"
                )
            payload = (game, current.ui, current.capture.target_mode, current.controls)
            prior_payload = (
                previous.capture.observation,
                previous.ui,
                previous.capture.target_mode,
                previous.controls,
            )
            if current.ui.revision == previous.ui.revision and payload != prior_payload:
                raise PerceptionError("semantic payload changed under the same UI revision")
            return payload, prior_payload

        try:
            before = read()
            if not before.capture.stable:
                raise PerceptionError("initial capture must be stable")
            if before.capture.observation != observation or before.ui.revision != expected_revision:
                raise PerceptionError("provided game observation or UI revision is stale")
            if (
                type(observation.context.actor) is not int
                or type(observation.player_id) is not int
                or observation.context.actor != observation.player_id
                or action not in observation.legal_actions
            ):
                raise PerceptionError("action is not legal for the current acting player")
            if self.calibration.confidence < self.min_confidence:
                raise PerceptionError("calibration confidence is too low")

            if placement:
                if (before.capture.target_mode, before.ui.active_tool) != (
                    action.kind,
                    action.kind,
                ):
                    if action.kind not in ("BUILD_SETTLEMENT", "BUILD_CITY"):
                        raise PerceptionError("focused drag supports settlement and city only")
                    self._activation_stage(before, action)
                    controls = tuple(
                        item
                        for item in before.controls
                        if item.control.action == action and item.control.gesture == "drag"
                    )
                    if len(controls) != 1:
                        raise PerceptionError("activation requires one exact located drag control")
                    control = controls[0].control
                    if (
                        control.control_id != before.ui.focused_control
                        or control.row_id is not None
                        or control.partner is not None
                    ):
                        raise PerceptionError(
                            "activation requires the exact already-focused control"
                        )
                    drag = getattr(self.transport, "drag", None)
                    if not callable(drag):
                        raise PerceptionError("transport does not support focused drag")
                    target = _point(
                        self.calibration.action_point(
                            observation.board, action, min_confidence=self.min_confidence
                        )
                    )
                    if captures >= self.max_captures:
                        raise PerceptionError("no capture remaining to verify another gesture")
                    self.needs_review = True
                    drag(*controls[0].point, *target)
                    previous = before
                    while captures < self.max_captures:
                        current = read()
                        progress(previous, current)
                        if current.capture.observation != observation:
                            raise PerceptionError("game changed during drag activation")
                        active = self._activation_stage(current, action)
                        if (
                            active
                            and current.capture.stable
                            and current.ui.revision > before.ui.revision
                        ):
                            before = current
                            break
                        previous = current
                        if captures < self.max_captures:
                            self.wait(self.poll_interval)
                    else:
                        return failure("capture budget exhausted without verified activation")
                confirmation = self._placement_stage(before, action)
                point = (
                    self._control_point(before, confirmation)
                    if confirmation is not None
                    else _point(
                        self.calibration.action_point(
                            observation.board,
                            action,
                            min_confidence=self.min_confidence,
                        )
                    )
                )
                confirmed = confirmation is not None
            else:
                offer = observation.context.offer
                if (
                    observation.context.kind != "TRADE_RESPONSE"
                    or offer is None
                    or row_id is None
                    or not validate_trade_offer(offer, observation, observation.context)
                    or before.ui.dialog_stage is not None
                    or before.ui.confirmation is not None
                    or before.ui.active_tool is not None
                    or before.capture.target_mode is not None
                ):
                    raise PerceptionError(
                        "incoming willingness requires the current funded offer and row"
                    )
                control = validate_trade_response(
                    before.ui,
                    action,
                    offer,
                    row_id=row_id,
                    expected_revision=expected_revision,
                    player_id=observation.player_id,
                )
                row = next(row for row in before.ui.trade_rows if row.row_id == row_id)
                if any(marker.player_id == observation.player_id for marker in row.responses):
                    raise PerceptionError("acting recipient already has a response marker")
                point = self._control_point(before, control)

            click(point)
            previous = before
            while captures < self.max_captures:
                current = read()
                game = current.capture.observation
                payload, prior_payload = progress(previous, current)
                newer = current.ui.revision > before.ui.revision
                if placement:
                    control = self._placement_stage(current, action, completed=game != observation)

                if game != observation:
                    if (
                        placement
                        and current.capture.stable
                        and newer
                        and game.context.version > observation.context.version
                        and _expected_transition(observation, action, game)
                    ):
                        result = UIExecutionResult(
                            "committed",
                            action,
                            observation.context.version,
                            current.ui.revision,
                            observation=game,
                            evidence=(
                                f"visible board: {action.kind} target={action.target} actor={observation.player_id} version={observation.context.version}->{game.context.version}",
                            ),
                        )
                        self.needs_review = False
                        return result
                    # A verified unstable render may settle, but a different placement may not.
                    if not (
                        placement
                        and not current.capture.stable
                        and newer
                        and game.context.version > observation.context.version
                        and _expected_transition(observation, action, game)
                    ):
                        raise PerceptionError(
                            "unexpected game change without exact verified placement"
                        )
                elif placement:
                    if confirmed:
                        if control is None and payload != prior_payload:
                            raise PerceptionError(
                                "confirmation disappeared without placement commitment"
                            )
                    elif control is not None:
                        if not newer:
                            raise PerceptionError(
                                "target confirmation requires a newer UI revision"
                            )
                        point = self._control_point(current, control)
                        if current.capture.stable:
                            click(point)
                            confirmed = True
                            previous = current
                            continue
                    elif payload != prior_payload:
                        raise PerceptionError("target click produced unexpected UI evidence")
                else:
                    if (
                        current.ui.phase != before.ui.phase
                        or current.ui.selected_action != action
                        or current.ui.active_tool is not None
                        or current.ui.confirmation is not None
                        or current.ui.dialog_stage not in (None, "willing")
                        or current.capture.target_mode is not None
                    ):
                        raise PerceptionError("incoming response changed selection or dialog")
                    rows = tuple(row for row in current.ui.trade_rows if row.row_id == row_id)
                    if len(rows) != 1:
                        raise PerceptionError("incoming offer row disappeared")
                    after_row = rows[0]
                    if after_row.revision != current.ui.revision or (
                        after_row.offer_id,
                        after_row.proposer,
                        after_row.give,
                        after_row.receive,
                    ) != (row.offer_id, row.proposer, row.give, row.receive):
                        raise PerceptionError("incoming offer row identity or terms changed")
                    own = tuple(
                        marker
                        for marker in after_row.responses
                        if marker.player_id == observation.player_id
                    )
                    if own and own[0].status == "rejected":
                        raise PerceptionError(
                            "acting recipient visibly rejected the incoming offer"
                        )
                    if own and own[0].status == "willing" and newer and current.capture.stable:
                        result = validate_acknowledgement(
                            before.ui,
                            current.ui,
                            observation,
                            game,
                            action,
                        )
                        result = replace(
                            result,
                            evidence=(
                                f"visible willing marker: row={row_id} offer={offer.offer_id} actor={observation.player_id} revision={current.ui.revision}",
                            ),
                        )
                        self.needs_review = False
                        return result
                    if payload != prior_payload and current.capture.stable:
                        raise PerceptionError(
                            "incoming response lacks the acting recipient's willing marker"
                        )
                previous = current
                if captures < self.max_captures:
                    self.wait(self.poll_interval)
            return failure("capture budget exhausted without verified outcome")
        except Exception as error:  # noqa: BLE001 - all ordinary boundary failures fail closed
            # BaseException deliberately propagates with the pre-input review lock intact.
            return failure(f"{type(error).__name__}: {error}")
