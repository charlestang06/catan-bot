"""Bind rendered opening decisions to the shared browser action executor."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
from math import dist, isfinite, sqrt
from time import monotonic, sleep

import numpy as np

from ...board import RulesConfig
from ...consequences import PUBLIC_BUILD_COSTS
from ...contracts import (
    RESOURCES,
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
    VisibleEvent,
)
from ...settlement_sites import settlement_exclusion
from ..capture import CaptureObservation
from ..errors import PerceptionError, PerceptionPending
from .canvas_board import _pixels, locate_canvas_robber, read_canvas_position
from .canvas_counter import (
    COUNTER,
    TAKE_COUNTER,
    counter_contents,
    counter_draft,
    counter_edits,
    counter_posted,
    counter_stage,
    directed_counter_rows,
    funded_draft,
)
from .canvas_development import CARD_INDEX, CARD_TITLES, DevelopmentTurn, card_stage
from .canvas_ledger import PLAYER_COLORS
from .canvas_market import CanvasMarket
from .canvas_turn import (
    BUILD_ASSET,
    BUILD_PROMPTS,
    CanvasReceipts,
    normal_view,
    tool_point,
    visible_offer_post,
    visible_robber_destination,
)
from .staged_execution import ActionStage, LocatedUIControl, StagedCapture
from .stock_belief import StockTracker
from .transitions import verifies_commit
from .ui import UIControl, UIState, UITradeResponse, UITradeRow

_SETTLEMENT = "BUILD_INITIAL_SETTLEMENT"
_ROAD = "BUILD_INITIAL_ROAD"
_RULES = RulesConfig.standard()
_CYAN = np.array((110, 187, 208))
_REPLIES = ("ACCEPT_TRADE", "REJECT_TRADE")
_REJECT_ACK_WAIT_SECONDS = 0.5
_COUNTER_ACK_WAIT_SECONDS = 1.0


def _setup_phase(ledger):
    text = ledger.prompt
    own = next(player.color for player in ledger.players if player.guest) == ledger.turn_color
    if (own and text == "Place Settlement") or (
        not own and text.endswith(" is Placing Settlement")
    ):
        return _SETTLEMENT
    if (own and text == "Place Road") or (not own and text.endswith(" is Placing Road")):
        return _ROAD
    return None


def _seat_ids(ledger, seat):
    guest = next(player for player in ledger.players if player.guest)
    rivals = {player.color for player in ledger.players if not player.guest}
    ordered_rivals = [color for color in PLAYER_COLORS if color in rivals]
    ordered_rivals.extend(sorted(rivals.difference(PLAYER_COLORS)))
    return dict(
        zip(
            (guest.color, *ordered_rivals),
            (seat, *(i for i in range(4) if i != seat)),
            strict=True,
        )
    )


def _setup_state(ledger, position, seat, *, normal=False, rolled_before_card=None):
    phase = _setup_phase(ledger)
    ids = _seat_ids(ledger, seat)
    actor = ids[ledger.turn_color]
    buildings = tuple(
        Building(vertex, ids[color], level) for vertex, color, level in position.buildings
    )
    roads = tuple(Road(edge, ids[color]) for edge, color in position.roads)
    board = position.board
    if phase is None and normal:
        view = Observation(
            seat,
            board,
            _RULES,
            DecisionContext("PLAY_TURN", actor, actor, 0),
            (),
            ZERO,
            ZERO,
            buildings,
            roads,
            0,
            (),
            bank=ledger.bank,
            development_cards_remaining=ledger.deck,
        )
        return normal_view(view, ledger, position, ids, rolled_before_card=rolled_before_card)
    if phase is None and not all(player.points == 2 for player in ledger.players):
        raise PerceptionPending("waiting for a settled opening prompt")
    building_counts = Counter(piece.owner for piece in buildings)
    road_counts = Counter(piece.owner for piece in roads)

    if any(
        building_counts[ids[player.color]] != player.points
        or road_counts[ids[player.color]]
        != player.points - (phase == _ROAD and ids[player.color] == actor)
        or player.points > 2
        or player.army
        or player.development
        for player in ledger.players
    ) or any(piece.level != 1 for piece in buildings):
        raise PerceptionPending("board pieces and public opening scores have not settled")
    if ledger.hand is None or ledger.deck != 25:
        raise PerceptionPending("the opening hand or development supply has not settled")
    if sum(ledger.bank) + sum(player.cards for player in ledger.players) != 95:
        raise PerceptionPending("the opening resource counters have not settled")

    actions = ()
    if actor == seat and phase == _SETTLEMENT:
        blocked = settlement_exclusion(board, buildings)
        actions = tuple(
            Action("BUILD_SETTLEMENT", target=vertex)
            for vertex in range(len(board.vertices))
            if vertex not in blocked
        )
    elif actor == seat and phase == _ROAD:
        connected = {
            vertex for road in roads if road.owner == seat for vertex in board.edges[road.edge]
        }
        unmatched = [
            piece.vertex
            for piece in buildings
            if piece.owner == seat and piece.vertex not in connected
        ]
        if len(unmatched) != 1:
            raise PerceptionError("could not identify the settlement waiting for its opening road")
        occupied = {road.edge for road in roads}
        actions = tuple(
            Action("BUILD_ROAD", target=edge)
            for edge, endpoints in enumerate(board.edges)
            if unmatched[0] in endpoints and edge not in occupied
        )

    players = tuple(
        sorted(
            (
                PublicPlayer(
                    ids[p.color],
                    p.points,
                    p.cards,
                    p.development,
                    roads_left=15 - road_counts[ids[p.color]],
                    settlements_left=5 - building_counts[ids[p.color]],
                    longest_road=p.road,
                )
                for p in ledger.players
            ),
            key=lambda player: player.player_id,
        )
    )
    return Observation(
        seat,
        board,
        _RULES,
        DecisionContext(phase or "PLAY_TURN", actor, actor, version=0),
        players,
        ledger.hand,
        (0, 0, 0, 0, 0),
        buildings,
        roads,
        next(tile.id for tile in board.tiles if tile.resource == "DESERT"),
        actions,
        bank=ledger.bank,
        development_cards_remaining=ledger.deck,
    )


def _bindings(view, position):
    first, second = position.board.edges[0]
    pitch = dist(position.vertex_points[first], position.vertex_points[second]) * sqrt(3)
    action_sets = {
        "BUILD_SETTLEMENT": position.vertex_points,
        "BUILD_CITY": position.vertex_points,
        "BUILD_ROAD": position.edge_points,
        "MOVE_ROBBER": position.robber_targets,
    }
    points = {
        action: (round(x, 1), round(y + (0 if action.kind == "MOVE_ROBBER" else 0.05) * pitch, 1))
        for action in view.legal_actions
        if action.kind in action_sets
        for x, y in (action_sets[action.kind][action.target],)
    }
    return points, pitch


def _patch(rgb, x, y, offsets):
    points = np.rint(np.array((x, y)) + offsets).astype(int)
    if np.any(points < 0) or np.any(points >= rgb.shape[:2][::-1]):
        return None
    return rgb[points[:, 1], points[:, 0]].astype(float)


def _preview(rgb, points, pitch):
    """Find the bright selected reticle and its cyan confirmation square."""
    angles = np.arange(12) * (np.pi / 6)
    ring = np.column_stack((np.cos(angles), np.sin(angles)))
    sides = np.array([(x, y) for x in (-0.15, 0.15) for y in (-0.09, 0, 0.09)])
    matched = []
    for action, (x, y) in points.items():
        radii = (0.18, 0.20, 0.23) if action.kind == "MOVE_ROBBER" else (0.095, 0.115, 0.131)
        # The center derives from board geometry. Small shifts account for
        # socket-specific piece anchors and canvas rounding.
        if not any(
            (sample := _patch(rgb, x, y + dy * pitch, ring * (radius * pitch))) is not None
            and np.count_nonzero(
                (sample.min(axis=1) > 195) & (np.ptp(sample, axis=1) < 55)
            ) >= 8
            for dy in (0, -0.028, 0.028)
            for radius in radii
        ):
            continue
        base = 0.47 if action.kind in ("BUILD_SETTLEMENT", "BUILD_CITY", "MOVE_ROBBER") else 0.50
        for offset in (0, -0.035, 0.035, -0.07, 0.07):
            cy = y - (base + offset) * pitch
            sample = _patch(rgb, x, cy, sides * pitch)
            if (
                sample is not None
                and np.count_nonzero(np.linalg.norm(sample - _CYAN, axis=1) < 65) >= 5
            ):
                matched.append((action, (x, round(cy, 1))))
                break
    if len(matched) > 1:
        raise PerceptionError("more than one placement confirmation appears active")
    return matched[0] if matched else None


class OpeningFrames:
    """Read rendered observations and bind each selected live action to its next gesture."""

    def __init__(self, transport, seat, *, normal=False):
        if seat not in range(4):
            raise ValueError("official browser seat must be an integer from zero to three")
        self.transport = transport
        self.input_pause = getattr(transport, "input_pause", None)
        self.seat = seat
        self._sample = None
        self._previous = None
        self._version = 0
        self._revision = 0
        self.pending_reason = None
        self.normal = normal
        self.receipts = CanvasReceipts()
        self.stock = StockTracker()
        self.development = DevelopmentTurn()
        self.replay_archive = None
        self.intent = None
        self._position = None
        self.market = None
        self._observed = None
        self._posted_offer = None
        self._offer_status = None
        self._counter_status = None
        self._counter_echo = None
        self._reply_status = None
        self._taken_counter = None
        self._turn_passed = False
        self.winner = None
        self.winner_score = None

    def with_policy(self, policy):
        if not self.normal:
            return policy
        self.market = CanvasMarket(policy)
        return self.market

    def screenshot(self):
        before = self.transport.read_ledger()
        image = self.transport.screenshot()
        after = self.transport.read_ledger()
        if not _same_capture(before, after):
            self.pending_reason = "the rendered ledger changed during screenshot capture"
            raise PerceptionPending(self.pending_reason)
        self._sample = image, after
        return image

    def _board_position(self, evidence, known_board=None):
        if known_board is None:
            return read_canvas_position(evidence)
        return read_canvas_position(evidence, known_board=known_board)

    def _placement_preview(self, evidence, points, pitch):
        return _preview(_pixels(evidence), points, pitch)

    def _observed_robber_tile(self, evidence, pitch):
        return locate_canvas_robber(_pixels(evidence), self._position.robber_targets, pitch)

    def click(self, x, y):
        self.transport.click(x, y)
        if self.replay_archive is not None:
            self.replay_archive.record("browser_click", {"point": (x, y)})

    def click_stage(self, stage):
        started_at = monotonic()
        self.click(*stage.control.point)
        self._remember_stage(stage, started_at=started_at)
        if stage.index == 0 and stage.control.control.action.kind in CARD_TITLES:
            clear_hover = getattr(self.transport, "clear_hover", None)
            if clear_hover is not None:
                clear_hover()

    def drag_stage(self, stage):
        started_at = monotonic()
        self.transport.drag(*stage.control.point, *stage.drag_to)
        self._remember_stage(stage, started_at=started_at)

    def _remember_stage(self, stage, *, started_at):
        action = stage.control.control.action
        if self.normal and self._previous[1].context.kind not in (_SETTLEMENT, _ROAD):
            ledger, _, points, pitch = self._previous[:4]
            if stage.index == 0:
                self._offer_status = None
                self._counter_status = None
                self._counter_echo = None
                self._reply_status = None
                self._turn_passed = False
                if action.kind == TAKE_COUNTER:
                    self._taken_counter = self.market.counter_selection
                view = replace(
                    self._observed,
                    events=(),
                    context=replace(self._observed.context, version=0, turn_number=0),
                )
                self.intent = _Intent(
                    action,
                    ledger,
                    view,
                    points,
                    pitch,
                    0,
                    self._version,
                    self.receipts.turns,
                    submitted_at=started_at if action.kind in _REPLIES else None,
                )
            elif self.intent is None or action != self.intent.action:
                raise PerceptionError("a live gesture has no matching prepared action")
            elif stage.index != self.intent.clicked + 1:
                raise PerceptionError("the live gesture is out of sequence")
            else:
                initial_draft = self.intent.counter_initial_draft
                if action.kind == COUNTER and stage.index == 1 and ledger.composer is not None:
                    initial_draft = counter_contents(ledger.composer)
                submitted_at = self.intent.submitted_at
                if action.kind == "OFFER_TRADE" and stage.index == (
                    sum(action.give) + sum(action.receive) + 1
                ):
                    submitted_at = started_at
                if (
                    action.kind == COUNTER and initial_draft is not None
                    and stage.index == len(counter_edits(initial_draft, action)) + 1
                    and self._counter_status != "counter_cancel"
                ):
                    submitted_at = started_at
                self.intent = replace(
                    self.intent,
                    clicked=stage.index,
                    counter_initial_draft=initial_draft,
                    closing_counter=self._counter_status == "counter_cancel",
                    submitted_at=submitted_at,
                )

    def read(self, screenshot):
        if self._sample is None or self._sample[0] is not screenshot:
            raise PerceptionError("opening reader requires a current browser and ledger capture")
        ledger = self._sample[1]
        previous = self._previous
        selection = None
        active = self._active(screenshot, ledger)
        if (
            active is None
            and previous
            and _setup_phase(ledger)
            and ledger.prompt == previous[0].prompt
            and _same_holdings(previous[0], ledger)
            and not (ledger.composer or ledger.discard or ledger.card_dialog or ledger.robbery or ledger.offers)
        ):
            old_view, points, pitch = previous[1:4]
            selection = self._placement_preview(screenshot, points, pitch)
            if selection:
                active = old_view, points, pitch, selection, 1
        if active:
            # The menu covers part of the board. The selected reticle must
            # match the unchanged ledger and one of the prior legal targets.
            view, points, pitch, selection, step = active
            selected = selection[0] if selection and step else None
            targets = (selection,) if selection else ()
        else:
            try:
                if ledger.discard is not None and self._position is not None:
                    # The discard panel obscures tiles. The public counters still
                    # validate the last visible occupancy before a discard decision.
                    position = self._position
                elif (
                    self.intent is not None
                    and self.intent.action.kind in ("MARITIME_TRADE", "FINALIZE_TRADE", TAKE_COUNTER)
                    and ledger.composer is not None
                    and ledger.turn_color == self.intent.ledger.turn_color
                ):
                    # A bank trade can leave its panel over the coastline.
                    # The published frame still requires the exact receipt.
                    position = self._position
                elif (
                    self.market is not None
                    and self.market.outstanding is not None
                    and previous
                    and _same_holdings(previous[0], ledger)
                ):
                    position = self._position
                elif (
                    ledger.winner_color is not None
                    and self._position is not None
                    and (self.intent is None or self.intent.action.kind == "BUY_DEVELOPMENT_CARD")
                ):
                    # The victory overlay masks the board. A card purchase cannot change it.
                    position = self._position
                elif (
                    self.intent is not None
                    and self.intent.action.kind in CARD_TITLES
                    and ledger.turn_color == self.intent.ledger.turn_color
                    and ledger.card_dialog is None
                ):
                    # Committing a card changes no piece locations until a forced action follows.
                    position = self._position
                else:
                    try:
                        position = self._board_position(screenshot)
                    except PerceptionError:
                        if self._position is None:
                            raise
                        # Overlays can hide a harbor or a numeral on the same
                        # verified board. Always reread the moving pieces.
                        position = self._board_position(
                            screenshot, known_board=self._position.board
                        )
                rolled = self.development.rolled_before_play
                if self.intent is not None and self.intent.action.kind in CARD_TITLES:
                    rolled = self.intent.view.context.has_rolled
                elif self.intent is not None and self.intent.action.kind == "ROLL":
                    rolled = True
                same_robber_prompt = (
                    previous
                    and self.intent is None
                    and self._position is not None
                    and ledger.prompt == previous[0].prompt == "Place Robber"
                    and ledger.feed == previous[0].feed
                    and _same_holdings(previous[0], ledger)
                )
                if same_robber_prompt:
                    position = replace(position, robber_tile=self._position.robber_tile)
                try:
                    view = _setup_state(
                        ledger, position, self.seat, normal=self.normal, rolled_before_card=rolled,
                    )
                except PerceptionPending:
                    if not same_robber_prompt:
                        raise
                    # While placement is still pending, the raised robber can
                    # cover a piece. Retain the verified occupancy, but use
                    # the current board geometry for the next input.
                    position = replace(
                        position,
                        buildings=self._position.buildings,
                        roads=self._position.roads,
                    )
                    view = _setup_state(
                        ledger, position, self.seat, normal=self.normal, rolled_before_card=rolled,
                    )
                if self.normal:
                    opening = _setup_phase(ledger) is not None
                    ledger = self.stock.observe(ledger, position, opening=opening)
                    if (view.bank, view.development_cards_remaining) != (ledger.bank, ledger.deck):
                        view = replace(view, bank=ledger.bank, development_cards_remaining=ledger.deck)
                        if not opening:
                            view = normal_view(
                                view, ledger, position, _seat_ids(ledger, self.seat),
                                rolled_before_card=rolled,
                            )
                    if self.stock.bank is not None:
                        view = replace(view, bank_lower_bound=self.stock.bank.lower)
                self._validate_paid_build(view, ledger)
            except PerceptionError as error:
                if self._saw_turn_pass(ledger):
                    view, points, pitch = self.intent.view, self.intent.points, self.intent.pitch
                    position = self._position
                    step = 1
                    selected, targets = None, ()
                    active = True
                    self._turn_passed = True
                else:
                    self.pending_reason = str(error)
                    raise PerceptionPending(str(error)) from error
            else:
                points, pitch = _bindings(view, position)
                selected = None
                if view.context.kind in (_SETTLEMENT, _ROAD):
                    targets = tuple(points.items())
                else:
                    targets = tuple(_normal_bindings(view, ledger, points))
                step = 0

        changed = previous and (
            previous[1] != view
            or (self.normal and _setup_phase(ledger) is None and previous[0].feed != ledger.feed)
        )
        version = self._version + int(bool(changed) and not active)
        before_roll = None
        if (
            self.intent is not None
            and self.intent.action.kind == "ROLL"
            and self.intent.ledger.prompt == "Roll Dice"
            and ledger.turn_color == self.intent.ledger.turn_color
            and ledger.prompt in ("Your Turn", "Place Robber", "Select Cards to Discard")
        ):
            before_roll = self.intent.ledger
        events = (
            self.receipts.events
            if active
            else self.receipts.updated(
                ledger,
                _seat_ids(ledger, self.seat),
                version,
                confirmed_monopoly=self._confirmed_monopoly(),
                before_roll=before_roll,
            )
        )
        observed = replace(
            view,
            events=events,
            context=replace(view.context, version=version, turn_number=self.receipts.turns),
        )
        if not active:
            observed = self._visible_inventory_receipt(ledger, observed, version)
            observed = self._visible_domestic_receipt(ledger, observed, version)
            observed = self._visible_robber_receipt(ledger, observed, version)
            observe_hands = getattr(getattr(self.market, "policy", None), "observe_hand_evidence", None)
            if callable(observe_hands):
                observe_hands(
                    observed,
                    self.receipts.hand_events,
                    ledger.offers,
                    _seat_ids(ledger, self.seat),
                    continuous=self.receipts.hand_continuous,
                )
            self._verify_normal_receipt(observed, bool(changed), ledger)
            self.development.advance(observed)
            self._position = position
            if observed.context.kind == "GAME_END":
                winner = observed.context.actor
                self.winner = winner
                self.winner_score = (
                    observed.own_victory_points
                    if winner == observed.player_id
                    else ledger.winner_score
                    or next(p.victory_points for p in observed.players if p.player_id == winner)
                )
            if self.normal:
                if self.development.last_use is not None and observed.context.actor == self.seat:
                    observed = replace(
                        observed,
                        context=replace(
                            observed.context,
                            has_played_development_card=True,
                        ),
                    )
                card_options = self.development.menu(observed, ledger)
                observed = replace(
                    observed,
                    legal_actions=(*observed.legal_actions, *(a for a, _ in card_options)),
                )
                targets = (*targets, *card_options)
            observed, targets = self._market_decisions(observed, ledger, targets)
            if len(targets) == 1 and targets[0][0].kind in (*_REPLIES, "FINALIZE_TRADE", TAKE_COUNTER):
                selected = targets[0][0]
        if any(not all(isfinite(coordinate) and coordinate >= 0 for coordinate in point)
               for _, point in targets):
            raise PerceptionPending("waiting for the action controls to return inside the browser frame")
        payload = (ledger, view, points, pitch, selection, targets, step)
        self._version = version
        if previous != payload:
            self._revision += 1
        self._previous = payload
        self._observed = observed
        self.pending_reason = None
        closed_reply = (
            active
            and self.intent is not None
            and self.intent.action.kind in _REPLIES
            and all(row.row_id != self.intent.action.offer_id for row in ledger.offers)
        )
        ui = UIState(
            self._revision,
            self._version,
            observed.context.kind,
            selected_action=selected,
            dialog_stage="turn_passed"
            if self._turn_passed
            else self._offer_status
            if self._offer_status is not None
            else self._counter_status
            if self._counter_status is not None
            else self._reply_status
            if active and self._reply_status is not None
            else "response_closed"
            if closed_reply
            else "confirmation"
            if selected
            else None,
            trade_rows=self._offer_rows(ledger),
        )
        stages = tuple(self._stage(view, action, point, step) for action, point in targets)
        return StagedCapture(
            CaptureObservation(
                observed, 1.0, True, True, screenshot_sha256=sha256(screenshot).hexdigest()
            ),
            ui,
            stages=stages,
            bank_visible=ledger.bank_visible,
            deck_visible=ledger.deck_visible,
        )

    def _stage(self, view, action, point, step):
        drop = None
        if (
            step == 1
            and view.context.kind == "PLAY_TURN"
            and action.kind in CARD_TITLES
            and self.intent.card_dialog_step is None
        ):
            targets = self._position.robber_targets
            if not targets:
                raise PerceptionError("the development card has no verified board drop target")
            drop = targets[len(targets) // 2]
        return ActionStage(
            LocatedUIControl(self._control(action, step, drag=drop is not None), point),
            index=step,
            drag_to=drop,
        )

    def _confirmed_monopoly(self):
        if (
            self.intent is not None
            and self.intent.action.kind == "PLAY_MONOPOLY"
            and self.intent.card_dialog_step is not None
            and self.intent.clicked == self.intent.card_dialog_step + 1
        ):
            return self.seat, self.intent.action.resource
        return None

    def _saw_turn_pass(self, ledger):
        intent = self.intent
        if intent is None or intent.action.kind != "END_TURN":
            return False
        if ledger.turn_color != intent.ledger.turn_color:
            return True
        if ledger.prompt != "Answer Trade":
            return False
        ids = _seat_ids(ledger, self.seat)
        receipts = CanvasReceipts()
        receipts.updated(intent.ledger, ids, 1)
        return any(
            e.kind == "DICE_ROLL" and e.actor not in (None, self.seat) and e.sequence == 2
            for e in receipts.updated(ledger, ids, 2)
        )

    def _active(self, screenshot, ledger):
        intent = self.intent
        if intent is None:
            return None
        action = intent.action
        step = intent.clicked + 1
        if action.kind == COUNTER:
            return self._counter_stage(ledger, intent, step)
        if action.kind in _REPLIES:
            self._reply_status = None
            ids = _seat_ids(ledger, self.seat)
            current = next((row for row in ledger.offers if row.row_id == action.offer_id), None)
            if current is None:
                # Rejecting cannot authorize a transfer. An expired row only
                # closes the reply stage; the next frame rebuilds current holdings.
                if action.kind == "REJECT_TRADE" or self._reply_closed_without_transfer(
                    ledger, intent, ids
                ):
                    return intent.view, intent.points, intent.pitch, None, step
                return None
            original = next(row for row in intent.ledger.offers if row.row_id == action.offer_id)
            if any(
                getattr(current, field) != getattr(original, field)
                for field in ("proposer", "recipient", "give", "receive", "give_any", "receive_any")
            ):
                raise PerceptionError("the live incoming offer changed while answering it")
            addressed = tuple(
                status for color, status in current.responses if ids[color] == self.seat
            )
            expected = "willing" if action.kind == "ACCEPT_TRADE" else "rejected"
            if addressed == (expected,):
                return intent.view, intent.points, intent.pitch, None, step
            if addressed:
                raise PerceptionError("the visible reply disagrees with the selected response")
            # The banner can name a different respondent while this offer remains visible.
            # The exact row and its controls still identify our reply.
            if (
                action.kind == "ACCEPT_TRADE"
                and ledger.composer is None
                and intent.submitted_at is not None
                and any(asset == "icon_check" for asset, _ in original.replies)
                and tuple(asset for asset, _ in current.replies) == ("icon_x",)
                and self._reply_closed_without_transfer(ledger, intent, ids)
            ):
                # The row can drop Accept while keeping Reject available.
                # Acknowledge the input while still requiring proof of payment.
                self._reply_status = "accept_control_cleared"
                return intent.view, intent.points, intent.pitch, None, step
            if (
                action.kind == "REJECT_TRADE"
                and ledger.composer is None
                and intent.submitted_at is not None
                and all(asset != "icon_x" for asset, _ in current.replies)
                and (
                    ledger.prompt != "Answer Trade"
                    or any(
                        row.row_id != current.row_id and row.recipient == current.recipient and row.replies
                        for row in ledger.offers
                    )
                )
            ):
                self._reply_status = "reject_control_cleared"
                return intent.view, intent.points, intent.pitch, None, step
            if ledger.turn_color not in (original.proposer, original.recipient):
                return None
            if (
                action.kind == "REJECT_TRADE"
                and ledger.composer is None
                and intent.submitted_at is not None
                and monotonic() - intent.submitted_at >= _REJECT_ACK_WAIT_SECONDS
            ):
                # A rejection cannot transfer cards. Let the turn continue and
                # retire this exact row even if the site leaves it unmarked.
                self._reply_status = "response_unacknowledged"
                return intent.view, intent.points, intent.pitch, None, step
            raise PerceptionPending("waiting for the addressed trade reply")
        if action.kind == "DISCARD_BATCH" and ledger.prompt == "Select Cards to Discard":
            # Other seats discard concurrently, changing the bank and their hands.
            # Keep checking our own selection before each click, including submit.
            if (
                ledger.hand is not None and ledger.hand == intent.ledger.hand
                and ledger.turn_color == intent.ledger.turn_color
                and ledger.development == intent.ledger.development
                and tuple(p.color for p in ledger.players if p.guest)
                == tuple(p.color for p in intent.ledger.players if p.guest)
                and step <= sum(action.give)
            ):
                point = _discard_step(action, ledger.discard, step)
                return intent.view, intent.points, intent.pitch, (action, point), step
            return None
        if not _same_holdings(intent.ledger, ledger):
            return None
        if action.kind == "BUILD_ROAD" and intent.view.context.free_roads:
            if step != 1:
                return None
            popover = self._placement_preview(screenshot, {action: intent.points[action]}, intent.pitch)
            if popover is None:
                return None
            point = popover[1]
        elif action.kind in BUILD_ASSET:
            if BUILD_PROMPTS.get(ledger.prompt) != action.kind:
                if (
                    step == 1
                    and ledger.prompt == intent.ledger.prompt
                    and ledger.composer is None
                    and ledger.card_dialog is None
                    and not ledger.offers
                ):
                    tool = tool_point(ledger, f"{BUILD_ASSET[action.kind]}_{ledger.turn_color}")
                    if tool is not None:
                        return intent.view, intent.points, intent.pitch, (action, tool), 0
                raise PerceptionPending("waiting for the selected building tool or its receipt")
            point = intent.points[action]
            if step >= 2:
                popover = self._placement_preview(screenshot, {action: point}, intent.pitch)
                if popover is None or step != 2:
                    raise PerceptionPending("waiting for the selected building to commit")
                point = popover[1]
        elif action.kind == "OFFER_TRADE" and step > sum(action.give) + sum(action.receive) + 1:
            self._offer_status = None
            old_rows = {row.row_id for row in intent.ledger.offers}
            matches = [
                row
                for row in ledger.offers
                if row.exact and row.row_id
                and row.row_id not in old_rows
                and row.proposer == ledger.turn_color
                and (row.give, row.receive) == (action.give, action.receive)
            ]
            if len(matches) != 1:
                draft = ledger.composer
                if (
                    not ledger.offers and _same_holdings(intent.ledger, ledger)
                    and (draft is None or (
                        draft.exact and (draft.give, draft.receive) == (action.give, action.receive)
                    ))
                ):
                    if ledger.offer_refused and not intent.ledger.offer_refused:
                        self._offer_status = "offer_refused"
                    elif (
                        intent.submitted_at is not None
                        and monotonic() - intent.submitted_at >= 4
                    ):
                        if draft is None or self._visible_offer_post(ledger):
                            self._offer_status = "offer_closed"
                        elif ledger.feed == intent.ledger.feed:
                            self._offer_status = "offer_unacknowledged"
                    if self._offer_status is not None:
                        return intent.view, intent.points, intent.pitch, None, step
                raise PerceptionPending("waiting for the exact newly posted player offer")
            self._posted_offer = matches[0]
            return intent.view, intent.points, intent.pitch, None, step
        elif action.kind in ("MARITIME_TRADE", "OFFER_TRADE") and ledger.composer:
            point = _trade_step(intent, ledger)
        elif action.kind in CARD_TITLES and step == 1 and ledger.card_dialog is None:
            card_options = self.development.menu(intent.view, ledger)
            point = next((point for candidate, point in card_options if candidate == action), None)
            if point is None:
                raise PerceptionPending("waiting for the focused development card")
        elif action.kind in CARD_TITLES and ledger.card_dialog is not None:
            if ledger.card_dialog.title != CARD_TITLES[action.kind]:
                raise PerceptionError("the visible development-card dialog does not match the chosen card")
            if intent.card_dialog_step is None:
                intent = self.intent = replace(intent, card_dialog_step=step)
            point = card_stage(action, ledger.card_dialog, step - intent.card_dialog_step + 1)
        elif action.kind == "MOVE_ROBBER" and ledger.prompt == "Place Robber" and step == 1:
            preview = self._placement_preview(screenshot, {action: intent.points[action]}, intent.pitch)
            if preview is None:
                raise PerceptionPending("waiting for the selected robber hex confirmation")
            point = preview[1]
        elif action.kind == "MOVE_ROBBER" and ledger.prompt == "Select Player to Rob":
            return self._victim_stage(screenshot, ledger, intent, step)
        else:
            return None
        return intent.view, intent.points, intent.pitch, (action, point), step

    def _visible_offer_post(self, ledger):
        guest = next(player for player in ledger.players if player.guest)
        return visible_offer_post(self.intent.ledger.feed, ledger.feed, guest.name, self.intent.action)

    @staticmethod
    def _reply_events(ledger, intent, ids):
        receipts = CanvasReceipts()
        receipts.updated(intent.ledger, ids, 1)
        return tuple(event for event in receipts.updated(ledger, ids, 2) if event.sequence == 2)

    def _reply_closed_without_transfer(self, ledger, intent, ids, *, events=None):
        if ledger.hand is None or ledger.development != intent.ledger.development:
            return False
        if events is None:
            events = self._reply_events(ledger, intent, ids)
        if any(
            event.kind == "DOMESTIC_TRADE" and self.seat in (event.actor, event.recipient)
            for event in events
        ):
            return False
        gains = [
            event.receive for event in events
            if event.kind == "RESOURCE_GAIN" and event.actor == self.seat
        ]
        return ledger.hand == tuple(
            held + sum(bundle[i] for bundle in gains) for i, held in enumerate(intent.view.hand)
        )

    def _counter_stage(self, ledger, intent, step):
        action = intent.action
        initial_draft = intent.counter_initial_draft
        self._counter_status = None
        prior = next(row for row in intent.ledger.offers if row.row_id == action.offer_id)
        current = next((row for row in ledger.offers if row.row_id == action.offer_id), None)
        if intent.closing_counter:
            if ledger.composer is not None:
                raise PerceptionPending("waiting for the expired counter draft to close")
            if current is not None:
                raise PerceptionError("the original offer reappeared while closing its expired draft")
            self._counter_status = "counter_expired"
            return intent.view, intent.points, intent.pitch, None, step
        if initial_draft is not None and intent.clicked > len(counter_edits(initial_draft, action)):
            ids = _seat_ids(ledger, self.seat)
            names = {ids[p.color]: p.name for p in ledger.players}
            draft = ledger.composer
            matching_draft = draft is None or (
                draft.exact and (draft.give, draft.receive) == (action.give, action.receive)
            )
            if matching_draft and counter_posted(
                intent.ledger.feed, ledger.feed, action, names[self.seat], names[action.partner]
            ):
                if (
                    ledger.hand != intent.ledger.hand
                    and not self._reply_closed_without_transfer(ledger, intent, ids)
                ):
                    # A fast payment still needs the normal trade transition.
                    return None
                self._counter_status = "counter_posted"
                return intent.view, intent.points, intent.pitch, None, step
            if (
                draft is not None and matching_draft and current is not None
                and ledger.hand == intent.ledger.hand and ledger.development == intent.ledger.development
                and any(
                    b.control_id == "action-button-trade" and b.asset == "icon_x" and b.point is not None
                    for b in ledger.toolbar
                )
            ):
                known_ids = {row.row_id for row in intent.ledger.offers}
                echoes = [
                    row.row_id for row in ledger.offers
                    if row.row_id is not None and row.row_id not in known_ids and row.exact
                    and (row.proposer, row.recipient) == (prior.proposer, prior.recipient)
                    and (row.give, row.receive) == (action.receive, action.give)
                    and row.counter is None and not row.responses
                    and tuple(asset for asset, _ in row.replies) == ("icon_x",)
                ]
                if len(echoes) == 1:
                    self._counter_status = "counter_row_visible"
                    self._counter_echo = echoes[0]
                    return intent.view, intent.points, intent.pitch, None, step
            if (
                draft is None and not ledger.counter_closed and intent.submitted_at is not None
                and monotonic() - intent.submitted_at >= _COUNTER_ACK_WAIT_SECONDS
                and ledger.feed == intent.ledger.feed and _same_holdings(intent.ledger, ledger)
            ):
                self._counter_status = "counter_unacknowledged"
                return intent.view, intent.points, intent.pitch, None, step
            if current is not None:
                raise PerceptionPending("waiting for the exact counteroffer posting receipt")
            explicitly_closed = ledger.counter_closed and not intent.ledger.counter_closed
            if not explicitly_closed:
                events = self._reply_events(ledger, intent, ids)
                later_roll = any(
                    event.kind == "DICE_ROLL" and event.actor not in (None, action.partner)
                    for event in events
                )
                resumed_play = (
                    not ledger.offers
                    and matching_draft
                    and (ledger.prompt == "Your Turn" or ledger.prompt.endswith("'s Turn"))
                )
                if not (later_roll or resumed_play) or not self._reply_closed_without_transfer(
                    ledger, intent, ids, events=events
                ):
                    raise PerceptionPending("waiting for the exact counteroffer posting receipt")
        if current is not None and any(
            getattr(current, field) != getattr(prior, field)
            for field in ("proposer", "recipient", "give", "receive", "give_any", "receive_any")
        ):
            raise PerceptionError("the original offer changed before counter submission")
        composer = ledger.composer
        if composer is not None and initial_draft is None:
            allowed_give = {prior.receive, funded_draft(prior.receive, intent.view.hand)}
            allowed_receive = {prior.give}
            if not prior.exact:
                allowed_give.add(ZERO)
                allowed_receive.add(ZERO)
            if (
                composer.give not in allowed_give or composer.receive not in allowed_receive
                or composer.give_any not in (0, prior.receive_any)
                or composer.receive_any not in (0, prior.give_any)
            ):
                raise PerceptionPending("waiting for the original offer's verified counter prefill")
            initial_draft = counter_contents(composer)
        if current is None:
            # The bot can end its turn while the abandoned draft remains open.
            # Closing that exact draft cannot transfer cards, even if the next
            # player's roll has already changed the ledger.
            if composer is None:
                self._counter_status = "counter_expired"
                return intent.view, intent.points, intent.pitch, None, step
            close = [b.point for b in ledger.toolbar if b.control_id == "action-button-trade"
                     and b.asset == "icon_x" and b.point is not None]
            if (
                counter_contents(composer) != counter_draft(initial_draft, action, intent.clicked)
                or len(close) != 1
            ):
                raise PerceptionPending("waiting for the expired counter's exact close control")
            self._counter_status = "counter_cancel"
            return intent.view, intent.points, intent.pitch, (action, close[0]), step
        if composer is None:
            raise PerceptionPending("waiting for the original offer's counter draft")
        holdings = ledger
        if ledger.hand is None and ledger.unreserved_hand is not None:
            # An unfunded prefill can contain cards that were never held.
            reserved = funded_draft(composer.give, intent.view.hand)
            reconstructed = tuple(
                held + draft for held, draft in zip(ledger.unreserved_hand, reserved, strict=True)
            )
            holdings = replace(ledger, hand=reconstructed)
        if not _same_holdings(intent.ledger, holdings):
            raise PerceptionPending("waiting for consistent holdings or an expired counteroffer")
        point = counter_stage(
            composer,
            tool_point(ledger, "icon_trade_opponents_check"),
            initial_draft,
            action,
            intent.clicked,
        )
        return intent.view, intent.points, intent.pitch, (action, point), step

    def _victim_stage(self, screenshot, ledger, intent, step):
        action = intent.action
        dialog = ledger.robbery
        if dialog is None:
            raise PerceptionPending("waiting for the robber victim controls")
        if action.partner is None or step not in (2, 3):
            raise PerceptionPending("waiting for the exact steal receipt")
        actual_tile = self._observed_robber_tile(screenshot, intent.pitch)
        if actual_tile != action.target:
            guest = next(player for player in ledger.players if player.guest)
            actual_tile = visible_robber_destination(
                intent.ledger.feed, ledger.feed, guest.name, intent.view.board
            )
            if actual_tile != action.target:
                raise PerceptionPending("waiting for the robber on the selected hex")
        ids = _seat_ids(ledger, self.seat)
        expected = {
            option.partner
            for option in intent.view.legal_actions
            if option.kind == "MOVE_ROBBER" and option.target == actual_tile
        }
        if {ids[color] for color, _, _ in dialog.choices} != expected:
            raise PerceptionError("the displayed victims disagree with the selected robber hex")
        _, point, selected = next(item for item in dialog.choices if ids[item[0]] == action.partner)
        if step == 3:
            if not selected:
                raise PerceptionPending("waiting for the chosen victim's visible selection")
            point = dialog.confirm
        if point is None:
            raise PerceptionPending("waiting for the exact robber victim control to be actionable")
        view = replace(intent.view, robber_tile=actual_tile)
        return view, intent.points, intent.pitch, (action, point), step

    def _market_decisions(self, view, ledger, targets):
        if self.market is None or view.context.kind == "GAME_END":
            return view, targets
        self.market.observe_turn_owner(view, ledger.prompt)
        if view.context.kind == "DISCARD":
            action = self.market.discard(view)
            return (
                replace(view, legal_actions=(action,)),
                ((action, _discard_step(action, ledger.discard, 0)),),
            )
        if ledger.composer is not None and not ledger.composer.exact:
            return replace(view, legal_actions=()), ()
        ids = _seat_ids(ledger, self.seat)
        self.market.clear_ended_turn_quote(view, ledger, ids)
        incoming = self.market.incoming(view, ledger, ids)
        if incoming is not None:
            return incoming
        if self.market.outstanding is not None:
            self.market.counter_selection = None
            if callable(getattr(self.market.policy, "choose_visible_deal", None)):
                selected = self.market.select_live_deal(view, ledger, ids)
                if selected is None:
                    return replace(view, legal_actions=()), ()
                action, point = selected
                return replace(view, legal_actions=(action,)), ((action, point),)
            action = self.market.finalize(view, ledger, ids)
            if action is None:
                counter = self.market.accept_counter(view, ledger, ids)
                if counter is None:
                    return replace(view, legal_actions=()), ()
                action, point = counter
                return replace(view, legal_actions=(action,)), ((action, point),)
            row = next(row for row in ledger.offers if row.row_id == action.offer_id)
            point = next(point for color, point in row.willing if ids[color] == action.partner)
            return replace(view, legal_actions=(action,)), ((action, point),)
        if (
            any(row.recipient is not None for row in ledger.offers)
            and ledger.prompt == "Answer Trade"
        ):
            return replace(view, legal_actions=()), ()
        action = self.market.offer_action(view, ledger)
        if action is None:
            return view, targets
        return (
            replace(view, legal_actions=(*view.legal_actions, action)),
            (*targets, (action, tool_point(ledger, "icon_trade"))),
        )

    def _control(self, action, step, *, drag=False):
        partner = (
            action.partner
            if action.kind in ("FINALIZE_TRADE", TAKE_COUNTER)
            else self.seat
            if action.kind in _REPLIES
            else None
        )
        return UIControl(
            f"canvas:{action.kind}:{action.target}:{step}:{action.offer_id}:{partner}",
            self._revision,
            action,
            "drag" if drag else "click",
            row_id=action.offer_id,
            partner=partner,
        )

    def _offer_rows(self, ledger):
        ids = _seat_ids(ledger, self.seat)
        rows = []
        for row in ledger.offers:
            if row.row_id is None or (not row.exact and ids.get(row.recipient) != self.seat):
                continue
            choice = self.market.counter_selection if self.market is not None else None
            if choice is not None and choice[0].offer_id == row.row_id and ids[row.proposer] == self.seat:
                # Bind the selected seller's actual check to the same directed
                # terms used in the buyer menu, including during revalidation.
                action, parent = choice
                matches = [
                    option for option in directed_counter_rows((row,), row.proposer, parent)
                    if ids[option.proposer] == action.partner
                ]
                if len(matches) != 1:
                    continue
                row = matches[0]
            responses = {ids[color]: "willing" for color, _ in row.willing}
            responses.update((ids[color], status) for color, status in row.responses)
            markers = tuple(UITradeResponse(player, status) for player, status in responses.items())
            controls = tuple(
                self._control(
                    Action(
                        "FINALIZE_TRADE",
                        partner=p.player_id,
                        give=row.give,
                        receive=row.receive,
                        offer_id=row.row_id,
                    ),
                    0,
                )
                for p in markers
                if row.exact and ids[row.proposer] == self.seat and p.status == "willing"
            )
            if row.recipient is not None and ids[row.recipient] == self.seat:
                reply_assets = {"icon_x": "REJECT_TRADE"}
                if row.exact:
                    reply_assets["icon_check"] = "ACCEPT_TRADE"
                controls += tuple(
                    self._control(Action(reply_assets[asset], offer_id=row.row_id), 0)
                    for asset, _ in row.replies
                    if asset in reply_assets
                )
            parent_id = None
            if choice is not None and choice[0].offer_id == row.row_id:
                action, parent_id = choice
                controls += (self._control(action, 0),)
            rows.append(
                UITradeRow(
                    row.row_id,
                    row.row_id,
                    ids[row.proposer],
                    row.give,
                    row.receive,
                    self._revision,
                    markers,
                    controls,
                    parent_id,
                    ids.get(row.recipient),
                    row.give_any,
                    row.receive_any,
                )
            )
        return tuple(rows)

    def _validate_paid_build(self, view, ledger):
        intent = self.intent
        if intent is None or intent.action.kind not in BUILD_ASSET:
            return
        action = intent.action
        placed = (
            Road(action.target, self.seat) in view.roads
            if action.kind == "BUILD_ROAD"
            else Building(action.target, self.seat, 2 if action.kind == "BUILD_CITY" else 1)
            in view.buildings
        )
        free_roads = intent.view.context.free_roads
        if free_roads:
            if not placed or view.context.free_roads not in (0, free_roads - 1):
                raise PerceptionPending("waiting for the exact free road and remaining placements")
            if view.hand != intent.view.hand or (
                intent.ledger.bank_visible and ledger.bank_visible and view.bank != intent.view.bank
            ):
                raise PerceptionPending("a free road cannot debit the player's cards or bank")
            self.intent = None
            return
        if not placed:
            raise PerceptionPending("waiting for the exact paid piece on the board")
        if view.context.actor == self.seat:
            expected = tuple(
                n - amount
                for n, amount in zip(
                    intent.view.hand,
                    PUBLIC_BUILD_COSTS[action.kind],
                    strict=True,
                )
            )
            if view.hand != expected:
                raise PerceptionPending(
                    "the paid piece is visible but its card debit has not settled"
                )
            self.intent = None

    def _visible_robber_receipt(self, ledger, observed, version):
        intent = self.intent
        if intent is None or intent.action.kind != "MOVE_ROBBER":
            return observed
        action, before = intent.action, intent.view
        if (
            action.partner is None or ledger.robbery is not None
            or observed.context.turn_owner != before.context.turn_owner
            or observed.buildings != before.buildings or observed.roads != before.roads
            or observed.development != before.development
            or any(
                event.kind == "STEAL" and event.sequence > intent.version
                and self.seat in (event.actor, event.recipient)
                for event in observed.events
            )
        ):
            return observed
        changes = tuple(after - old for after, old in zip(observed.hand, before.hand, strict=True))
        if changes.count(1) != 1 or changes.count(0) != len(RESOURCES) - 1:
            return observed
        deltas = {self.seat: 1, action.partner: -1}
        if any(
            after.resource_count - old.resource_count != deltas.get(old.player_id, 0)
            for old, after in zip(before.players, observed.players, strict=True)
        ):
            return observed
        receipt = VisibleEvent(
            version, "STEAL", actor=self.seat, recipient=action.partner,
            resource=RESOURCES[changes.index(1)], count=1,
        )
        candidate = replace(observed, events=(*observed.events, receipt))
        return candidate if verifies_commit(before, action, candidate) else observed

    def _visible_domestic_receipt(self, ledger, observed, version):
        intent = self.intent
        if intent is None or intent.action.kind not in ("FINALIZE_TRADE", "ACCEPT_TRADE"):
            return observed
        action = intent.action
        before = intent.view
        if action.kind == "ACCEPT_TRADE":
            offer = before.context.offer
            if offer is None or (offer.offer_id, offer.recipient) != (action.offer_id, self.seat):
                return observed
            partner = offer.proposer
            give, receive = offer.for_player(self.seat)
            receipt = VisibleEvent(
                version, "DOMESTIC_TRADE", actor=partner, recipient=self.seat,
                give=receive, receive=give,
            )
        else:
            partner = action.partner
            if partner is None:
                return observed
            give, receive = action.give, action.receive
            receipt = VisibleEvent(
                version, "DOMESTIC_TRADE", actor=self.seat, recipient=partner,
                give=give, receive=receive,
            )
        same_turn = observed.context.turn_owner == before.context.turn_owner
        own_roll_pending = (
            not same_turn and action.kind == "ACCEPT_TRADE" and intent.clicked > 0
            and observed.context.kind == "PLAY_TURN" and ledger.prompt == "Roll Dice"
            and observed.context.actor == observed.context.turn_owner == self.seat
            and not observed.context.has_rolled and observed.robber_tile == before.robber_tile
            and (
                not (intent.ledger.bank_visible and ledger.bank_visible)
                or observed.bank == before.bank
            )
        )
        if (
            not (same_turn or own_roll_pending)
            or any(row.row_id == action.offer_id for row in ledger.offers)
            or observed.buildings != before.buildings
            or observed.roads != before.roads
            or observed.development != before.development
            or any(
                event.kind == "DOMESTIC_TRADE" and event.sequence > intent.version
                and self.seat in (event.actor, event.recipient)
                for event in observed.events
            )
        ):
            return observed
        paid = sum(give) - sum(receive)
        deltas = {self.seat: -paid, partner: paid}
        if any(
            new.resource_count - old.resource_count != deltas.get(old.player_id, 0)
            for old, new in zip(before.players, observed.players, strict=True)
        ):
            return observed
        candidate = replace(observed, events=(*observed.events, receipt))
        return candidate if verifies_commit(before, action, candidate) else observed

    def _visible_inventory_receipt(self, ledger, observed, version):
        intent = self.intent
        if intent is None:
            return observed
        if all((intent.ledger.bank_visible, ledger.bank_visible, intent.ledger.deck_visible, ledger.deck_visible)):
            return observed
        before = intent.view
        action = intent.action
        if action.kind == "BUY_DEVELOPMENT_CARD":
            if (
                observed.context.turn_owner != before.context.turn_owner
                or observed.context.turn_owner != self.seat
                or (
                    intent.ledger.deck_visible and ledger.deck_visible
                    and observed.development_cards_remaining != before.development_cards_remaining - 1
                )
            ):
                return observed
        elif action.kind == "DISCARD_BATCH":
            if (
                intent.clicked < sum(action.give)
                or ledger.discard is not None
                or ledger.prompt == "Select Cards to Discard"
            ):
                return observed
        elif action.kind == "MARITIME_TRADE":
            if (
                intent.clicked <= sum(action.give) + sum(action.receive)
                or observed.context.turn_owner != before.context.turn_owner
                or observed.buildings != before.buildings or observed.roads != before.roads
                or observed.development != before.development
                or any(
                    after.resource_count != previous.resource_count
                    for previous, after in zip(before.players, observed.players, strict=True)
                    if previous.player_id != self.seat
                )
                or any(
                    event.kind == action.kind and event.actor == self.seat
                    and event.sequence > intent.version
                    for event in observed.events
                )
            ):
                return observed
        else:
            return observed
        receipt = VisibleEvent(
            version, action.kind, actor=self.seat, count=sum(action.give) or 1,
            give=action.give, receive=action.receive,
        )
        candidate = replace(observed, events=(*observed.events, receipt))
        if verifies_commit(before, action, candidate):
            return candidate
        return observed

    def _verify_normal_receipt(self, observed, changed, ledger=None):
        intent = self.intent
        if intent is None or not changed or intent.action.kind in (*BUILD_ASSET, "OFFER_TRADE"):
            return
        kind = intent.action.kind
        previous = replace(
            intent.view,
            context=replace(intent.view.context, version=intent.version, turn_number=intent.turn),
        )
        bank_visible = intent.ledger.bank_visible and (ledger is None or ledger.bank_visible)
        deck_visible = intent.ledger.deck_visible and (ledger is None or ledger.deck_visible)
        if kind == "MARITIME_TRADE" and bank_visible:
            expect_bank = tuple(
                n + give - receive
                for n, give, receive in zip(
                    previous.bank,
                    intent.action.give,
                    intent.action.receive,
                    strict=True,
                )
            )
            if observed.bank != expect_bank:
                raise PerceptionPending("waiting for the exact bank-trade stock change")
        if kind in ("FINALIZE_TRADE", TAKE_COUNTER) and bank_visible and observed.bank != previous.bank:
            raise PerceptionPending("a player trade cannot change the bank")
        if kind == "BUY_DEVELOPMENT_CARD" and (
            (deck_visible and observed.development_cards_remaining != previous.development_cards_remaining - 1)
            or (bank_visible and observed.bank
            != tuple(
                count + paid
                for count, paid in zip(
                    previous.bank,
                    PUBLIC_BUILD_COSTS[kind],
                    strict=True,
                )
            ))
        ):
            raise PerceptionPending("waiting for the development-card bank and deck changes")
        if kind == "DISCARD_BATCH" and bank_visible and any(
            after < before + count
            for after, before, count in zip(
                observed.bank,
                previous.bank,
                intent.action.give,
                strict=True,
            )
        ):
            raise PerceptionPending("waiting for the discarded resources to enter the bank")
        if kind == "PLAY_MONOPOLY" and bank_visible:
            resource = RESOURCES.index(intent.action.resource)
            expect = 19 - previous.bank[resource]
            if observed.bank != previous.bank or observed.hand[resource] != expect:
                raise PerceptionPending("waiting for all cards of the selected resource")
        # Estimates inform the policy, but only visible stock can prove a receipt.
        availability = {}
        if not bank_visible:
            availability["bank"] = None
        if not deck_visible:
            availability["development_cards_remaining"] = None
        counter_row = None
        if kind == COUNTER and previous.context.offer is None:
            counter_row = next(
                (row for row in self._offer_rows(intent.ledger) if row.row_id == intent.action.offer_id), None
            )
        if not verifies_commit(
            replace(previous, **availability), intent.action, replace(observed, **availability),
            counter_row=counter_row,
        ):
            raise PerceptionPending(f"waiting for the visible {kind} receipt")
        if kind == "BUY_DEVELOPMENT_CARD":
            self.development.bought(previous, observed)
        elif kind in CARD_TITLES:
            self.development.played(kind, previous, observed)
        elif kind == "ROLL" and self.development.last_use is not None:
            self.development.rolled_before_play = True
        self.intent = None

    def development_audit(self):
        if self._previous is None:
            return None
        ledger = self._previous[0]
        tools = dict(ledger.card_tools)
        return {
            "prompt": ledger.prompt,
            "fresh": self.development.fresh,
            "last_played": self.development.last_use,
            "visible_card_controls": [kind for kind, index in CARD_INDEX.items() if index in tools],
            "card_dialog_open": ledger.card_dialog is not None,
            "discard_open": ledger.discard is not None,
            "trade_composer_open": ledger.composer is not None,
        }

    def after_action(self, result):
        kind = result.action.kind
        draft_give, draft_receive = result.action.give, result.action.receive
        if kind == "END_TURN" and result.status == "pending" and self._turn_passed:
            self.intent = None
            self._turn_passed = False
            self.development.reset()
        if kind in (*_REPLIES, COUNTER) and result.status in ("pending", "committed"):
            if kind == COUNTER and self._counter_status in ("counter_posted", "counter_row_visible"):
                for attempt in range(8):
                    try:
                        self._close_trade_draft(
                            self.transport.read_ledger(), draft_give, draft_receive, allow_off_turn=True
                        )
                        break
                    except PerceptionPending:
                        if attempt == 7:
                            raise
                        sleep(0.1)
            if kind == COUNTER and self._counter_echo is not None:
                self.market.replied.add(self._counter_echo)
            self.market.replied.add(result.action.offer_id)
            self.intent = None
            self._counter_echo = None
            self._counter_status = None
        if kind == "OFFER_TRADE" and result.status == "pending":
            if self.market is None or self.intent is None:
                raise PerceptionError("player offer no longer matches the prepared quote")
            before = replace(
                self.intent.view,
                events=self.receipts.events,
                context=replace(
                    self.intent.view.context,
                    version=self.intent.version,
                    turn_number=self.intent.turn,
                ),
            )
            if self._offer_status is not None:
                ledger = self.transport.read_ledger()
                if (
                    ledger.offers or not _same_holdings(self.intent.ledger, ledger)
                    or (
                        self._offer_status == "offer_unacknowledged"
                        and ledger.feed != self.intent.ledger.feed
                    )
                    or (
                        self._offer_status == "offer_closed" and ledger.composer is not None
                        and not self._visible_offer_post(ledger)
                    )
                ):
                    raise PerceptionError("the refused offer changed before its draft could close")
                self._close_trade_draft(ledger, result.action.give, result.action.receive)
                self.market.refused(before, result.action)
            elif self._posted_offer is not None:
                self.market.posted(
                    before, result.action, self._posted_offer, feed=self.intent.ledger.feed
                )
            else:
                raise PerceptionError("posted quote lacks a bound visible row")
            self._offer_status = None
            self.intent = self._posted_offer = None
        if kind in ("FINALIZE_TRADE", TAKE_COUNTER) and result.status == "committed":
            if kind == TAKE_COUNTER:
                _, original, _ = self.market.outstanding
                draft_give, draft_receive = original.give, original.receive
            self.market.settled(result, counter_binding=self._taken_counter)
            self._taken_counter = None
        if kind not in ("MARITIME_TRADE", "FINALIZE_TRADE", TAKE_COUNTER) or result.status != "committed":
            return
        ledger = self.transport.read_ledger()
        if ledger.composer is None:
            return
        if ledger.hand != result.observation.hand:
            raise PerceptionError("the displayed hand changed after trade settlement")
        self._close_trade_draft(ledger, draft_give, draft_receive, settled=True)

    def expire_quote(self, view):
        if self.market is None or not self.market.withdrawable() or view.context.actor != self.seat:
            return False
        row_id, terms, _ = self.market.outstanding
        ledger = self.transport.read_ledger()
        if not _same_quote_frame(self._previous[0], ledger) or ledger.hand != view.hand:
            return False
        row = next((offer for offer in ledger.offers if offer.row_id == row_id), None)
        if row is not None:
            if not row.exact or (row.give, row.receive) != (terms.give, terms.receive):
                raise PerceptionError("the expiring live quote's terms have changed")
            if row.proposer != ledger.turn_color or row.withdraw is None:
                return False
            if not _same_quote_frame(ledger, self.transport.read_ledger()):
                return False
            self.click(*row.withdraw)
            for _ in range(8):
                refreshed = self.transport.read_ledger()
                if not _same_holdings(ledger, refreshed):
                    raise PerceptionError("holdings changed while withdrawing the posted quote")
                if all(offer.row_id != row_id for offer in refreshed.offers):
                    ledger = refreshed
                    break
                sleep(0.06)
            else:
                raise PerceptionError("could not verify withdrawal of the exact posted quote")
        try:
            self._close_trade_draft(ledger, terms.give, terms.receive)
        except PerceptionPending:
            return False
        self.market.withdrawn()
        return True

    def _close_trade_draft(self, ledger, give, receive, *, allow_off_turn=False, settled=False):
        if ledger.composer is None:
            return
        allowed_give = {ZERO, give}
        if settled:
            # The retained draft may clamp its payment to the post-trade hand.
            allowed_give.add(funded_draft(give, ledger.hand))
        if (
            not ledger.composer.exact
            or ledger.composer.give not in allowed_give
            or ledger.composer.receive not in (ZERO, receive)
            or not allow_off_turn and not next(
                player.guest for player in ledger.players if player.color == ledger.turn_color
            )
        ):
            raise PerceptionError("the visible trade draft differs from the concluded quote")
        close = [
            button.point
            for button in ledger.toolbar
            if button.control_id == "action-button-trade"
            and button.asset == "icon_x"
            and button.point is not None
        ]
        if len(close) != 1:
            raise PerceptionPending("the trade composer has no exact close control")
        current = self.transport.read_ledger()
        if current.composer is None:
            return
        if (
            not current.composer.exact
            or not _same_holdings(ledger, current)
            or current.offers != ledger.offers
            or (current.composer.give, current.composer.receive)
            != (ledger.composer.give, ledger.composer.receive)
            or not any(
                button.control_id == "action-button-trade"
                and button.asset == "icon_x"
                and button.point == close[0]
                for button in current.toolbar
            )
        ):
            raise PerceptionPending("the trade composer changed before it could be closed")
        self.click(*close[0])
        for _ in range(8):
            if self.transport.read_ledger().composer is None:
                return
            sleep(0.06)
        raise PerceptionError("could not verify that the trade composer closed")


@dataclass(frozen=True)
class _Intent:
    action: Action
    ledger: object
    view: Observation
    points: dict
    pitch: float
    clicked: int
    version: int
    turn: int
    counter_initial_draft: tuple[int, ...] | None = None
    closing_counter: bool = False
    submitted_at: float | None = None
    card_dialog_step: int | None = None


def _same_holdings(before, after):
    return (
        before.turn_color == after.turn_color
        and (not (before.bank_visible and after.bank_visible) or before.bank == after.bank)
        and (not (before.deck_visible and after.deck_visible) or before.deck == after.deck)
        and before.hand == after.hand
        and tuple((p.color, p.points, p.cards, p.development) for p in before.players)
        == tuple((p.color, p.points, p.cards, p.development) for p in after.players)
    )


def _same_capture(before, after):
    if before.composer is not None and after.composer is not None:
        first, second = before.composer.give_buttons, after.composer.give_buttons
        if len(first) == len(second) and all(
            resource == next_resource and dist(point, next_point) <= 4
            for (resource, point), (next_resource, next_point) in zip(first, second, strict=True)
        ):
            # The live inventory can pulse available cards by a few pixels.
            before = replace(before, composer=replace(before.composer, give_buttons=second))
    return before == after


def _same_quote_frame(before, after):
    # Reserve exact matching for the row and terms. The unrelated draft card
    # controls can animate while the outstanding quote stays unchanged.
    drafts = [
        None if ledger.composer is None else (
            ledger.composer.give, ledger.composer.receive,
            ledger.composer.give_any, ledger.composer.receive_any,
        )
        for ledger in (before, after)
    ]
    return (
        _same_holdings(before, after)
        and before.prompt == after.prompt
        and before.feed == after.feed
        and before.offers == after.offers
        and drafts[0] == drafts[1]
    )


def _normal_bindings(view, ledger, points):
    for action in view.legal_actions:
        if action.kind == "BUILD_ROAD" and view.context.free_roads:
            point = points[action]
        elif action.kind in BUILD_ASSET:
            point = tool_point(ledger, f"{BUILD_ASSET[action.kind]}_{ledger.turn_color}")
        elif action.kind == "ROLL":
            point = ledger.roll
        elif action.kind == "END_TURN":
            point = tool_point(ledger, "icon_pass_turn")
        elif action.kind == "BUY_DEVELOPMENT_CARD":
            point = tool_point(ledger, "card_devcardback")
        elif action.kind == "MARITIME_TRADE":
            point = tool_point(ledger, "icon_trade")
        else:
            point = points.get(action)
        if point is not None:
            yield action, point


def _trade_step(intent, ledger):
    action = intent.action
    composer = ledger.composer
    expected = [0] * 10
    order = tuple(
        i for i, count in enumerate((*action.give, *action.receive)) for _ in range(count)
    )
    for index in order[: intent.clicked]:
        expected[index] += 1
    if not composer.exact or (*composer.give, *composer.receive) != tuple(expected):
        raise PerceptionPending("waiting for the exact bank-trade draft terms")
    if intent.clicked == len(order):
        asset = (
            "icon_trade_opponents_check"
            if action.kind == "OFFER_TRADE"
            else "icon_trade_bank_check"
        )
        point = tool_point(ledger, asset)
    elif intent.clicked > len(order):
        raise PerceptionPending("waiting for the bank trade receipts")
    else:
        index = order[intent.clicked]
        buttons = composer.give_buttons if index < 5 else composer.receive_buttons
        matching = {p for resource, p in buttons if resource == index % 5}
        point = next(iter(matching)) if len(matching) == 1 else None
    if point is None:
        raise PerceptionPending("waiting for one actionable bank-trade control")
    return point


def _discard_step(action, panel, step):
    order = tuple(resource for resource, count in enumerate(action.give) for _ in range(count))
    if panel is None or panel.required != len(order):
        raise PerceptionPending("waiting for the exact discard panel")
    expected = tuple(order[:step].count(resource) for resource in range(5))
    if panel.selected != expected or step > panel.required:
        raise PerceptionPending("waiting for the exact selected discard cards")
    if step == panel.required:
        point = panel.confirm
    else:
        options = {point for resource, point in panel.choices if resource == order[step]}
        point = next(iter(options)) if len(options) == 1 else None
    if point is None:
        raise PerceptionPending("waiting for an actionable discard control")
    return point
