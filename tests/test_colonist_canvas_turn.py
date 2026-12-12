from dataclasses import replace
from io import BytesIO
from itertools import pairwise
from types import SimpleNamespace

import pytest
from PIL import Image

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.colonist import attached_frames, canvas_opening
from catan_bot.adapters.colonist.canvas_board import CanvasPosition
from catan_bot.adapters.colonist.canvas_ledger import (
    CanvasButton,
    CanvasComposer,
    CanvasLedger,
    CanvasPlayer,
)
from catan_bot.adapters.colonist.canvas_market import CanvasMarket
from catan_bot.adapters.colonist.canvas_turn import CanvasReceipts, _normal_phase
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.adapters.colonist.staged_execution import StagedBrowserAdapter
from catan_bot.adapters.errors import InputNotDispatched, PerceptionError
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import RESOURCES, ZERO, Action, Building, DecisionContext, Observation

_TRAIL = [{"tokens": [{"kind": "text", "text": "Guest placed a Road"}]}]


@pytest.mark.parametrize("visible_wood", ["1", "2"])
def test_retained_draft_does_not_double_count_already_returned_cards(visible_wood):
    from catan_bot.adapters.colonist.canvas_ledger import _inventory

    guest = CanvasPlayer("red", True, 0, 2, 0, 0, 0)
    draft = (1, 0, 0, 0, 0)
    hand, _, unreserved = _inventory([[("card_lumber", visible_wood)]], guest, draft)
    assert hand == (2, 0, 0, 0, 0)
    assert unreserved == (draft if visible_wood == "1" else None)


@pytest.mark.parametrize("prompt", ["Opponent Answering Trade", "Opponent is Answering Trade"])
def test_opponent_answering_trade_keeps_post_roll_phase(prompt):
    assert _normal_phase(SimpleNamespace(prompt=prompt), own=False) == ("PLAY_TURN", True)


@pytest.mark.parametrize(("prompt", "rolled"), [
    ("Opponent Discarding", True),
    ("Opponent is Discarding", True),
    ("Opponent Placing 2 Roads", False),
    ("Opponent is Placing 1 Road", False),
])
def test_opponent_forced_actions_are_observable_without_guest_controls(prompt, rolled):
    assert _normal_phase(SimpleNamespace(prompt=prompt), own=False) == ("PLAY_TURN", rolled)


def test_other_players_discarding_hides_guest_play_controls():
    from catan_bot.adapters.colonist.canvas_turn import _normal_menu

    ledger = SimpleNamespace(prompt="Other Players Discarding")
    assert _normal_phase(ledger, own=True) == ("PLAY_TURN", True)
    assert _normal_menu(None, ledger) == ()


def test_game_end_counters_can_include_revealed_opponent_victory_cards():
    from catan_bot.adapters.colonist.canvas_turn import public_players
    from catan_bot.adapters.errors import PerceptionPending

    players = (
        CanvasPlayer("red", True, 0, 0, 0, 0, 0),
        CanvasPlayer("blue", False, 10, 0, 2, 3, 0),
    )
    buildings = tuple(Building(vertex, 1, 2) for vertex in (1, 3, 5))
    ledger = CanvasLedger("Game End", "blue", (19,) * 5, 25, players, winner_color="blue")
    ids = {"red": 0, "blue": 1}
    assert public_players(ledger, ids, buildings, ())[1].victory_points == 10
    with pytest.raises(PerceptionPending):
        public_players(replace(ledger, prompt="Blue's Turn", winner_color=None), ids, buildings, ())


def _feed(prefix, *tail):
    tokens = [{"kind": "text", "text": prefix}, *tail]
    return normalize_snapshot([*_TRAIL, {"tokens": tokens}])


def _icon(alt):
    return {"kind": "icon", "alt": alt}


def test_domestic_receipt_binds_exact_cards_and_named_seats():
    trade = _feed(
        "Guest gave ",
        _icon("Wool"),
        {"kind": "text", "text": " and got "},
        _icon("Brick"),
        _icon("Brick"),
        {"kind": "text", "text": " from Clary"},
    )
    players = (
        CanvasPlayer("red", True, 2, 2, 0, 0, 1, "Guest"),
        CanvasPlayer("green", False, 2, 2, 0, 0, 1, "Clary"),
    )
    ledger = CanvasLedger("Your Turn", "red", (19, 19, 19, 19, 19), 25, players, feed=trade)
    receipts = CanvasReceipts()
    (event,) = receipts.updated(ledger, {"red": 0, "green": 2}, 12)
    assert (event.kind, event.actor, event.recipient) == ("DOMESTIC_TRADE", 0, 2)
    assert event.give == (0, 0, 1, 0, 0)
    assert event.receive == (0, 2, 0, 0, 0)
    assert receipts.updated(ledger, {"red": 0, "green": 2}, 13) == (event,)
    payments = []
    audit = CanvasReceipts()
    audit.on_trade = payments.append
    audit.updated(replace(ledger, feed=normalize_snapshot(_TRAIL)), {"red": 0, "green": 2}, 11)
    audit.updated(ledger, {"red": 0, "green": 2}, 12)
    audit.updated(ledger, {"red": 0, "green": 2}, 13)
    assert payments == [event]


def test_group_trade_prompt_binds_incoming_offer_to_latest_visible_roller():
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer, _trade_turn_color

    guest = CanvasPlayer("red", True, 0, 0, 0, 0, 0, "Guest")
    rival = CanvasPlayer("blue", False, 0, 0, 0, 0, 0, "Blue")
    offer = CanvasOffer("blue", (1, 0, 0, 0, 0), (0, 1, 0, 0, 0), (), recipient="red")
    blue_roll = _feed("Blue rolled ", _icon("dice_1"), _icon("dice_6"))
    guest_roll = _feed("Guest rolled ", _icon("dice_2"), _icon("dice_3"))
    assert _trade_turn_color((guest, rival), guest, (offer,), blue_roll) == "blue"
    assert _trade_turn_color((guest, rival), guest, (offer,), guest_roll) is None
    empty = normalize_snapshot(())
    assert _trade_turn_color((guest, rival), guest, (offer,), empty, previous_turn_color="blue") == "blue"
    assert _trade_turn_color((guest, rival), guest, (), empty, previous_turn_color="blue") == "blue"
    assert _trade_turn_color((guest, rival), guest, (offer,), empty, previous_turn_color="red") is None
    assert _trade_turn_color((guest, rival), guest, (offer,), empty, previous_turn_color="orange") is None


def test_closed_accepted_offer_can_be_verified_from_exact_public_and_private_changes():
    from catan_bot.contracts import PublicPlayer, TradeOffer

    wood = (1, 0, 0, 0, 0)
    two_brick = (0, 2, 0, 0, 0)
    offer = TradeOffer("row-1", 1, 0, two_brick, wood)
    action = Action("ACCEPT_TRADE", offer_id=offer.offer_id)
    before = Observation(
        0, BoardSpec.standard(), RulesConfig.standard(),
        DecisionContext("TRADE_RESPONSE", 0, 1, 4, offer=offer),
        (PublicPlayer(0, 2, 1, 0), PublicPlayer(1, 2, 2, 0)),
        wood, (0,) * 5, (), (), 0, (action,),
    )
    after = replace(
        before, context=DecisionContext("PLAY_TURN", 1, 1, 5),
        hand=two_brick, players=(PublicPlayer(0, 2, 2, 0), PublicPlayer(1, 2, 1, 0)),
        legal_actions=(),
    )
    reader = SimpleNamespace(seat=0, intent=SimpleNamespace(action=action, view=before, version=4))
    ledger = SimpleNamespace(offers=())
    infer = canvas_opening.OpeningFrames._visible_domestic_receipt
    (receipt,) = infer(reader, ledger, after, 5).events
    assert (receipt.actor, receipt.recipient, receipt.give, receipt.receive) == (1, 0, two_brick, wood)
    for mismatch in (replace(after, hand=wood), replace(after, players=before.players)):
        assert infer(reader, ledger, mismatch, 5) == mismatch

    reader.intent.clicked = 1
    reader.intent.ledger = SimpleNamespace(bank_visible=True)
    own_roll = replace(after, context=DecisionContext("PLAY_TURN", 0, 0, 5))
    new_ledger = SimpleNamespace(offers=(), prompt="Roll Dice", bank_visible=True)
    assert infer(reader, new_ledger, own_roll, 5).events == (receipt,)
    rolled = replace(own_roll, context=replace(own_roll.context, has_rolled=True))
    different_stock = replace(own_roll, bank=ZERO)
    assert infer(reader, new_ledger, rolled, 5) == rolled
    assert infer(reader, new_ledger, different_stock, 5) == different_stock


def test_no_roll_feed_fallback_declines_only_a_unique_addressed_offer():
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer
    from catan_bot.contracts import PublicPlayer

    wood, brick = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0)
    view = Observation(
        0, BoardSpec.standard(), RulesConfig.standard(), DecisionContext("PLAY_TURN", 0, 0, 4),
        (PublicPlayer(0, 2, 1, 0), PublicPlayer(1, 2, 1, 0)), wood, ZERO, (), (), 0, (),
    )
    row = CanvasOffer(
        "blue", brick, wood, (), row_id="row-1", recipient="red",
        replies=(("icon_check", (10, 20)), ("icon_x", (30, 20))),
    )
    ledger = SimpleNamespace(
        prompt="Answer Trade", offers=(row,), players=(SimpleNamespace(color="red", guest=True),),
    )
    market = CanvasMarket(None)
    directed, bindings = market.incoming(view, ledger, {"red": 0, "blue": 1})
    reject = Action("REJECT_TRADE", offer_id="row-1")
    assert directed.legal_actions == (reject,)
    assert bindings == ((reject, (30, 20)),)
    ledger.offers = (row, replace(row, row_id="row-2"))
    assert market.incoming(view, ledger, {"red": 0, "blue": 1}) is None

    ledger.offers = (row,)
    accept = Action("ACCEPT_TRADE", offer_id="row-1")
    market.policy = SimpleNamespace(act=lambda directed: directed.legal_actions[0])
    market.observe_turn_owner(
        replace(view, context=replace(view.context, actor=1, turn_owner=1)),
        "Blue's Turn",
    )
    directed, bindings = market.incoming(view, ledger, {"red": 0, "blue": 1})
    assert accept in directed.legal_actions
    assert bindings == ((accept, (10, 20)),)


@pytest.mark.parametrize("previous_roller", ["Bot", "Guest", None])
def test_own_roll_receipt_across_a_game_feed_gap(previous_roller):
    players = (
        CanvasPlayer("red", True, 2, 0, 0, 0, 1, "Guest"),
        CanvasPlayer("green", False, 2, 0, 0, 0, 1, "Bot"),
    )
    first = (
        _feed(f"{previous_roller} rolled ", _icon("dice_1"), _icon("dice_1"))
        if previous_roller else normalize_snapshot(_TRAIL)
    )
    after = normalize_snapshot([{
        "tokens": [{"kind": "text", "text": "Guest rolled "}, _icon("dice_4"), _icon("dice_5")],
    }])
    before = CanvasLedger("Roll Dice", "red", (19,) * 5, 25, players, feed=first)
    current = replace(before, prompt="Your Turn", feed=after)
    receipts = CanvasReceipts()
    ids = {"red": 0, "green": 2}
    receipts.updated(before, ids, 11)
    events = receipts.updated(current, ids, 12, before_roll=before)
    expected = [(0, 9)] if previous_roller != "Guest" else []
    assert [(event.actor, event.count) for event in events if event.sequence == 12] == expected


def test_passed_turn_can_be_acknowledged_while_the_new_board_is_obscured(monkeypatch):
    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    position = CanvasPosition(board, vertices, edges, (), (), 0)
    players = tuple(
        CanvasPlayer(color, color == "red", 0, 0, 0, 0, 0)
        for color in ("red", "blue", "orange", "green")
    )
    button = (600, 600)

    class Transport:
        passed = False

        def read_ledger(self):
            return CanvasLedger(
                "Bot's Turn" if self.passed else "Your Turn",
                "blue" if self.passed else "red",
                (19,) * 5, 25, players, ZERO, ZERO,
                (CanvasButton("icon_pass_turn", None if self.passed else button),),
            )

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def click(self, *point):
            assert not self.passed and point == button
            self.passed = True

    transport = Transport()

    def read_position(_, *, known_board=None):
        if transport.passed:
            raise PerceptionError("the opponent's turn obscures the board")
        return position

    monkeypatch.setattr(canvas_opening, "read_canvas_position", read_position)
    reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    reader.development.last_use = "PLAY_KNIGHT_CARD"
    reader.development.last_change = 0
    adapter = StagedBrowserAdapter(
        transport=reader, reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True, enabled=True, poll_interval=0,
    )

    class Policy:
        def act(self, view):
            assert view.legal_actions == (Action("END_TURN"),)
            return view.legal_actions[0]

    result = adapter.play_action(Policy())
    assert result.status == "pending", result.reason
    assert result.observation is None
    assert transport.passed
    assert not adapter.needs_review
    reader.after_action(result)
    assert reader.intent is None
    assert reader.development.last_use is None


@pytest.mark.parametrize(
    "kind",
    ["ROLL", "BUILD_ROAD", "PAID_ROAD_LEDGER_FIRST", "MARITIME_TRADE", "BUY_DEVELOPMENT_CARD",
     "PURCHASE_WITHOUT_FEED", "WINNING_PURCHASE", "ATTACHED_MARITIME_TRADE",
     "HIDDEN_BANK_MARITIME_TRADE", "HIDDEN_BANK_MARITIME_WITHOUT_FEED"],
)
def test_normal_canvas_controls_follow_shared_policy_and_receipts(monkeypatch, kind):
    missing_trade_receipt = kind == "HIDDEN_BANK_MARITIME_WITHOUT_FEED"
    hidden_bank = kind == "HIDDEN_BANK_MARITIME_TRADE" or missing_trade_receipt
    attached = kind == "ATTACHED_MARITIME_TRADE" or hidden_bank
    if attached:
        kind = "MARITIME_TRADE"
    winning = kind == "WINNING_PURCHASE"
    missing_purchase_receipt = kind == "PURCHASE_WITHOUT_FEED"
    if winning or missing_purchase_receipt:
        kind = "BUY_DEVELOPMENT_CARD"
    ledger_first = kind == "PAID_ROAD_LEDGER_FIRST"
    if ledger_first:
        kind = "BUILD_ROAD"
    board = replace(BoardSpec.standard(), ports=())
    edge = 0
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    buildings = ((board.edges[edge][0], "red", 1),)
    if winning:
        from catan_bot.contracts import Building
        from catan_bot.settlement_sites import settlement_exclusion

        picked = []
        for level in (2, 2, 2, 2, 1):
            excluded = settlement_exclusion(board, tuple(picked))
            picked.append(
                Building(next(v for v in range(len(vertices)) if v not in excluded), 0, level)
            )
        buildings = tuple((piece.vertex, "red", piece.level) for piece in picked)
    position = CanvasPosition(board, vertices, edges, buildings, (), 0)
    roll_button, road_button, trade_button = (502, 440), (510, 560), (350, 560)
    send_button, give_button, take_button = (350, 470), (120, 561), (122, 410)
    building = kind == "BUILD_ROAD"
    trading = kind == "MARITIME_TRADE"
    buying = kind == "BUY_DEVELOPMENT_CARD"
    target = Action(kind, target=edge) if building else Action(kind)
    initial_hand = (1, 1, 0, 0, 0) if building else ZERO
    final_hand = ZERO
    if buying:
        initial_hand = (0, 0, 1, 1, 1)
    if trading:
        initial_hand = (4, 0, 0, 0, 0)
        final_hand = (0, 1, 0, 0, 0)
        target = Action(kind, give=initial_hand, receive=final_hand)
    expected_clicks = (
        [road_button, (edges[edge][0], edges[edge][1] + 4)]
        if building
        else [trade_button, *([give_button] * 4), take_button, send_button]
        if trading
        else [roll_button]
    )
    commit_count = len(expected_clicks)
    close_button = (351, 561)
    if trading:
        expected_clicks.append(close_button)
    filler = normalize_snapshot(_TRAIL)
    now = 0
    click_times = []

    def wait(seconds):
        nonlocal now
        now += seconds

    class Transport:
        def __init__(self):
            self.clicks = 0
            self.board_updated = not ledger_first

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            complete = self.clicks >= commit_count
            placed = building and complete and self.board_updated
            hand = final_hand if complete else initial_hand
            guest = CanvasPlayer(
                "red",
                True,
                9 if winning else 1,
                sum(hand),
                int(buying and complete),
                0,
                int(placed),
                "Guest",
            )
            bots = tuple(
                CanvasPlayer(color, False, 0, int(hidden_bank and color == "blue"), 0, 0, 0, color)
                for color in ("blue", "orange", "green")
            )
            prompt = (
                "Game End"
                if winning and complete
                else "Build Road"
                if building and self.clicks == 1
                else "Roll Dice"
                if kind == "ROLL" and not complete
                else "Your Turn"
            )
            toolbar = (
                CanvasButton(
                    "road_red",
                    road_button if building and not complete else None,
                    14 if placed else 15,
                ),
                CanvasButton("icon_trade", trade_button if trading and not self.clicks else None),
                CanvasButton("icon_trade_bank_check", send_button if self.clicks == 6 else None),
                CanvasButton("icon_pass_turn", (600, 560)),
                CanvasButton("card_devcardback", roll_button if buying and not complete else None),
                CanvasButton("icon_x", close_button, control_id="action-button-trade")
                if trading and self.clicks == commit_count
                else CanvasButton("unused", None),
            )
            composer = None
            if trading and 0 < self.clicks < commit_count:
                give = (min(4, self.clicks - 1), 0, 0, 0, 0)
                receive = final_hand if self.clicks == 6 else ZERO
                composer = CanvasComposer(give, receive, ((0, give_button),), ((1, take_button),))
            elif trading and self.clicks == commit_count:
                composer = CanvasComposer(ZERO, ZERO, (), ())
            feed = filler
            if complete and kind == "ROLL":
                feed = _feed("Guest rolled ", _icon("dice_2"), _icon("dice_4"))
            elif complete and buying and not missing_purchase_receipt:
                feed = _feed("Guest bought ", _icon("Development Card"))
            elif complete and trading and not missing_trade_receipt:
                feed = _feed(
                    "Guest gave bank ",
                    *[_icon("Lumber")] * 4,
                    {"kind": "text", "text": " and took "},
                    _icon("Brick"),
                )
            bank = list(19 - n for n in hand)
            if hidden_bank:
                bank[4 if complete else 0] -= 1
            return CanvasLedger(
                prompt,
                "red",
                tuple(bank),
                25 - int(buying and complete),
                (guest, *bots),
                hand,
                ((0, 0, 0, 0, 1) if winning else (1, 0, 0, 0, 0)) if buying and complete else ZERO,
                toolbar,
                roll_button if prompt == "Roll Dice" else None,
                composer,
                feed,
                winner_color="red" if winning and complete else None,
                bank_visible=not hidden_bank,
            )

        def click(self, x, y):
            want_x, want_y = expected_clicks[self.clicks]
            assert abs(x - want_x) < 2
            assert abs(y - want_y) < 2
            click_times.append(now)
            self.clicks += 1

    transport = Transport()

    def read_position(_):
        if winning and transport.clicks == commit_count:
            raise PerceptionError("victory overlay covers the board")
        if trading and transport.clicks == commit_count:
            raise PerceptionError("trade panel covers the coastline")
        if building and transport.clicks == commit_count:
            if not transport.board_updated:
                transport.board_updated = True
                return position
            return replace(position, roads=((edge, "red"),))
        return position

    if attached:
        transport._check = lambda: None
        transport.page = SimpleNamespace(evaluate=lambda _: True)
        transport.read_attached_frame = lambda: (transport.read_ledger(), [])
        transport.input_pause = lambda: wait(0.4)
        monkeypatch.setattr(attached_frames, "read_attached_position", read_position)
        monkeypatch.setattr(attached_frames, "monotonic", lambda: now)
        monkeypatch.setattr(attached_frames, "sleep", wait)
        reader = attached_frames.AttachedFrames(transport, 0, normal=True, action_pause=1)
    else:
        monkeypatch.setattr(canvas_opening, "read_canvas_position", read_position)
        reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        max_captures=20,
        **({"wait": wait} if attached else {}),
    )

    class Policy:
        def act(self, view):
            assert target in view.legal_actions
            return target

    result = adapter.play_action(Policy())
    assert result.status == "committed", result.reason
    reader.after_action(result)
    assert transport.clicks == len(expected_clicks)
    assert result.observation.hand == final_hand
    if attached:
        expected_bank = (18, 18, 19, 19, 19) if hidden_bank else (19, 18, 19, 19, 19)
        if missing_trade_receipt:
            assert sum(result.observation.bank) == sum(expected_bank)
        else:
            assert result.observation.bank == expected_bank
        assert click_times[0] == pytest.approx(0.5)
        assert all(later - earlier == pytest.approx(0.2)
                   for earlier, later in pairwise(click_times[:commit_count]))
    if winning:
        assert result.observation.context.kind == "GAME_END"
        assert result.observation.own_victory_points == 10
        assert reader.winner == 0
        assert reader.winner_score == 10


@pytest.mark.parametrize(
    "scenario",
    [
        "original", "withdraw", "counter", "scored-menu", "owner counter", "owner wrong seller", "beside wildcard counter", "rejected", "other bot",
        "wrong receipt", "expired parent", "refused", "unacknowledged", "closed", "retained draft",
        "attached pacing", "closed before next production",
    ],
)
def test_policy_posts_and_resolves_exact_player_offer(monkeypatch, scenario):
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer
    from catan_bot.dynamic_market import QuoteRequest

    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    position = CanvasPosition(board, vertices, edges, ((0, "red", 1),), (), 0)
    give, receive = (0, 0, 1, 0, 0), (0, 1, 0, 0, 0)
    revised_receive = (0, 2, 0, 0, 0)
    retained = scenario == "retained draft"
    attached = scenario == "attached pacing"
    scored = scenario in ("scored-menu", "beside wildcard counter", "owner counter")
    failed_post = scenario in ("refused", "unacknowledged", "closed")
    counter = scenario not in (
        "original", "withdraw", "retained draft", "closed before next production",
    ) and not (failed_post or attached)
    withdraw = scenario in ("withdraw", "rejected", "other bot", "wrong receipt", "owner wrong seller") or failed_post
    counter_point = (625, 185)
    trade, pay, pick, post, finalize = (350, 560), (120, 561), (122, 410), (350, 470), (650, 210)
    now = 0.0
    click_times = []

    def wait(seconds):
        nonlocal now
        now += seconds

    class Transport:
        clicks = 0
        response = False
        move_picker = False

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            pending = self.clicks == 4
            complete = self.clicks >= 5 and not withdraw
            players = (
                CanvasPlayer("red", True, 1, 2 if complete and counter else 1, 0, 0, 0, "Guest"),
                CanvasPlayer("blue", False, 0, 1, 0, 0, 0, "A"),
                CanvasPlayer("orange", False, 0, 0, 0, 0, 0, "B"),
                CanvasPlayer("green", False, 0, 2 if counter and not complete else 1, 0, 0, 0, "C"),
            )
            composer = None
            if 1 <= self.clicks <= 4 or retained and self.clicks == 5:
                composer = CanvasComposer(
                    give if self.clicks >= 2 else ZERO,
                    receive if self.clicks >= 3 else ZERO,
                    ((2, (pay[0], pay[1] + 53) if attached and now < click_times[0] + 0.2 else pay),),
                    ((1, (pick[0] + 3, pick[1]) if self.move_picker else pick),),
                )
            offer = CanvasOffer(
                "red",
                give,
                receive,
                (("blue", (620, 210)),) if self.response and scored
                else (("blue", (620, 210)), ("green", finalize)) if self.response and not counter else (),
                "row-17",
                (676, 210),
            )
            refused = pending and scenario == "refused"
            offers = (offer,) if pending and not failed_post else ()
            log = list(_TRAIL)
            if self.clicks >= 4 and scenario == "closed":
                log.append({"tokens": [
                    {"kind": "text", "text": "Guest wants to give "},
                    _icon("Wool"), {"kind": "text", "text": " for "}, _icon("Brick"),
                ]})
            if self.response and counter:
                color, name = ("blue", "A") if scenario == "other bot" else ("green", "C")
                recipient = "B" if scenario == "wrong receipt" else "Guest"
                log.append({"tokens": [
                    {"kind": "text", "text": f"{name} proposed counter offer to {recipient}, offering "},
                    _icon("Brick"), _icon("Brick"),
                    {"kind": "text", "text": " for "}, _icon("Wool"),
                ]})
                if pending:
                    row = CanvasOffer(
                        color, revised_receive, give, (), "row-18", recipient="red",
                        replies=(("icon_check", counter_point),),
                    )
                    if scenario in ("owner counter", "owner wrong seller"):
                        seller = "green" if scenario == "owner counter" else "blue"
                        row = CanvasOffer(
                            "red", give, revised_receive, ((seller, counter_point),), "row-18", (676, 266),
                        )
                    offers = (row,) if scenario == "expired parent" else (offer, row)
                    if scenario == "beside wildcard counter":
                        unresolved = replace(row, row_id="wildcard-counter", give_any=1)
                        offers = (offer, unresolved, row)
                if scenario == "beside wildcard counter":
                    log.append({"tokens": [
                        {"kind": "text", "text": "C proposed counter offer to Guest, offering "},
                        _icon("Brick"), _icon("Brick"), _icon("Any Resource"),
                        {"kind": "text", "text": " for "}, _icon("Wool"),
                    ]})
            if complete:
                log.append({"tokens": [
                    {"kind": "text", "text": "Guest gave "},
                    _icon("Wool"),
                    {"kind": "text", "text": " and got "},
                    _icon("Brick"), *([_icon("Brick")] if counter else []),
                    {"kind": "text", "text": " from C"},
                ]})
            return CanvasLedger(
                "Answer Trade" if pending else "Your Turn",
                "red",
                (19, 17 if counter else 18, 17, 19, 19),
                25,
                players,
                (revised_receive if counter else receive) if complete else give,
                ZERO,
                (
                    CanvasButton("icon_trade", trade if not self.clicks else None),
                    CanvasButton("icon_trade_opponents_check", post if self.clicks == 3 else None),
                    CanvasButton("icon_pass_turn", (600, 560)),
                    CanvasButton("icon_x", (676, 210)
                                 if pending and failed_post or retained and self.clicks == 5 else None,
                                 control_id="action-button-trade"),
                ),
                composer=composer,
                feed=normalize_snapshot(log),
                offers=offers,
                offer_refused=refused,
            )

        def click(self, x, y):
            resolution = (676, 210) if withdraw else counter_point if counter else finalize
            assert (x, y) == (trade, pay, pick, post, resolution, (676, 210))[self.clicks]
            click_times.append(now)
            self.clicks += 1

    class Policy:
        def propose_quote(self, view, history):
            audience = (1, 3) if scored else (3,)
            return QuoteRequest(audience, give, receive) if history.remaining == 3 else None

        def choose_partner(self, view, quote, willing):
            assert quote.quote_id == "row-17"
            assert willing == (3,)
            return willing[0]

        def act(self, view):
            if view.context.kind == "TRADE_RESPONSE":
                kind = "REJECT_TRADE" if scenario == "rejected" else "ACCEPT_TRADE"
                return Action(kind, offer_id=view.context.offer.offer_id)
            return Action("END_TURN")

    class ScoredPolicy(Policy):
        def choose_visible_deal(self, view, quote, willing, counters):
            assert willing == (1,)
            selected, = counters
            assert selected.offer_id == "row-18"
            assert selected.proposer == 3
            assert (selected.give, selected.receive) == (revised_receive, give)
            return selected

    transport = Transport()
    if scenario in ("unacknowledged", "closed"):
        monkeypatch.setattr(canvas_opening, "monotonic", lambda: transport.clicks * 5)
    if attached:
        transport._check = lambda: None
        transport.page = SimpleNamespace(evaluate=lambda _: True)
        transport.read_attached_frame = lambda: (transport.read_ledger(), [])
        transport.input_pause = lambda: wait(0.4)
        monkeypatch.setattr(attached_frames, "read_attached_position", lambda _: position)
        monkeypatch.setattr(attached_frames, "monotonic", lambda: now)
        monkeypatch.setattr(attached_frames, "sleep", wait)
        reader = attached_frames.AttachedFrames(transport, 0, normal=True, action_pause=1)
    else:
        monkeypatch.setattr(canvas_opening, "read_canvas_position", lambda _: position)
        reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    policy = reader.with_policy(ScoredPolicy() if scored else Policy())
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        max_captures=20,
        **({"wait": wait} if attached else {}),
    )

    posted = adapter.play_action(policy)
    assert posted.status == "pending", posted.reason
    if attached:
        assert click_times == pytest.approx([0.5, 0.7, 0.9, 1.1])
    reader.after_action(posted)
    if failed_post:
        assert posted.reason == {
            "refused": "No one has wanted resource",
            "unacknowledged": "No posting acknowledgement appeared for the prepared offer",
            "closed": "The posted offer closed without a visible settlement",
        }[scenario]
        after = adapter.observe().capture.observation
        assert after.hand == give
        assert after.legal_actions == (Action("END_TURN"),)
        assert reader.market.outstanding is None
        assert reader.market.history.history_for(after).remaining == 2
        assert transport.clicks == 5
        return
    assert not adapter.observe().capture.observation.legal_actions
    assert transport.clicks == 4
    transport.response = True
    if scenario == "expired parent":
        assert not adapter.observe().capture.observation.legal_actions
        assert transport.clicks == 4
        return
    if withdraw:
        reader.market.resolve_after = 0
        view = adapter.observe().capture.observation
        transport.move_picker = scenario == "withdraw"
        assert reader.expire_quote(view)
        after = adapter.observe().capture.observation
        assert after.hand == give
        assert after.legal_actions == (Action("END_TURN"),)
        assert reader.market.outstanding is None
        assert transport.clicks == 5
        return
    settled = adapter.play_action(policy)
    assert settled.status == "committed", settled.reason
    assert settled.action.partner == 3
    assert settled.observation.hand == (revised_receive if counter else receive)
    if counter:
        assert settled.action.kind == "ACCEPT_COUNTER_TRADE"
        assert settled.action.offer_id == "row-18"
    if scenario == "closed before next production":
        later = replace(transport.read_ledger(), hand=(1, *receive[1:]))
        assert later.composer is None
        monkeypatch.setattr(transport, "read_ledger", lambda: later)
    reader.after_action(settled)
    assert reader.market.outstanding is None
    if scenario == "closed before next production":
        assert transport.clicks == 5
    if retained:
        assert transport.clicks == 6
        assert transport.read_ledger().composer is None


def test_settled_trade_draft_can_clip_the_payment_to_the_remaining_hand():
    guest = CanvasPlayer("red", True, 4, 1, 0, 0, 2, "Guest")
    give, receive = (0, 0, 0, 0, 2), (0, 0, 0, 1, 0)
    hand, close = (0, 0, 0, 0, 1), (225, 633)
    ledger = CanvasLedger(
        "Your Turn", "red", (19,) * 5, 24, (guest,), hand,
        toolbar=(CanvasButton("icon_x", close, control_id="action-button-trade"),),
        composer=CanvasComposer(hand, receive, (), ()),
    )

    class Transport:
        closed = False

        def click(self, x, y):
            assert (x, y) == close
            self.closed = True

        def read_ledger(self):
            if self.closed:
                return replace(ledger, composer=None)
            return replace(ledger, feed=_feed("Guest has reconnected"))

    transport = Transport()
    reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    with pytest.raises(PerceptionError, match="differs"):
        reader._close_trade_draft(ledger, give, receive)
    assert not transport.closed
    reader._close_trade_draft(ledger, give, receive, settled=True)
    assert transport.closed


@pytest.mark.parametrize(
    "mode", [
        "willing", "closed", "reject control cleared", "other respondent after reject",
        "next offer appears", "next offer after accept", "unacknowledged",
        "settled", "settled then production",
        "closed then production", "attached willingness", "attached rejection",
        "settled then monopoly", "settled then theft",
        "rejected after feed gap", "beside wildcard", "wildcard", "wildcard declined",
    ],
)
def test_incoming_player_reply_keeps_willingness_separate_from_transfer(monkeypatch, mode):
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer

    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    position = CanvasPosition(board, vertices, edges, ((0, "red", 1),), (), 0)
    give, receive = (0, 1, 0, 0, 0), (0, 0, 1, 0, 0)
    feed_gap = mode == "rejected after feed gap"
    later_roll = mode.endswith("then production") or feed_gap
    attached = mode in ("attached willingness", "attached rejection")
    monopoly = mode == "settled then monopoly"
    theft = mode == "settled then theft"
    after_trade = ZERO if monopoly or theft else (0, 1, 0, 1, 0) if later_roll else give
    without_trade = (0, 0, 1, 1, 0)
    wildcard = mode.startswith("wildcard")
    next_offer = mode in ("next offer appears", "next offer after accept")
    other_respondent = mode == "other respondent after reject"
    rejects = (
        mode in ("closed", "reject control cleared", "attached rejection", "next offer appears", "unacknowledged")
        or other_respondent or wildcard or feed_gap
    )
    action_kind = "REJECT_TRADE" if rejects else "ACCEPT_TRADE"
    reply_point = (610, 220)
    initial_log = [
        *_TRAIL,
        {
            "tokens": [
                {"kind": "text", "text": "Bot rolled "},
                _icon("dice_2"),
                _icon("dice_4"),
            ]
        },
    ]
    now = 0.0
    click_times = []
    read_times = []

    def wait(seconds):
        nonlocal now
        now += seconds

    class Transport:
        clicks = 0

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            answered = self.clicks == 1
            settled = answered and mode.startswith("settled")
            still_visible = not answered or attached or next_offer or other_respondent or mode in (
                "willing", "reject control cleared", "unacknowledged", "beside wildcard",
            )
            hand = after_trade if settled else without_trade if answered and later_roll else receive
            replies = (("icon_check", reply_point), ("icon_x", (580, 220)))
            if answered and mode in ("reject control cleared", "attached rejection"):
                replies = (("icon_check", reply_point),)
            elif answered and mode == "next offer after accept":
                replies = (("icon_x", (580, 220)),)
            elif answered and mode != "unacknowledged":
                replies = ()
            offer = CanvasOffer(
                "blue",
                ZERO if wildcard else give,
                receive,
                (),
                "row-23",
                recipient="red",
                replies=replies,
                responses=(("red", "willing"),) if answered and mode in ("attached willingness", "willing", "beside wildcard") else (),
                counter=(520, 220) if mode == "wildcard declined" else None,
                give_any=int(wildcard),
            )
            players = (
                CanvasPlayer("red", True, 1, sum(hand), 0, 0, 0, "Guest"),
                CanvasPlayer("blue", False, 0, 1 + int(answered and (monopoly or theft)), 0, 0, 0, "Bot"),
                CanvasPlayer("orange", False, 0, 0, 0, 0, 0, "B"),
                CanvasPlayer("green", False, 0, 0, 0, 0, 0, "C"),
            )
            events = [] if answered and feed_gap else initial_log
            if settled:
                events = [
                    *events,
                    {
                        "tokens": [
                            {"kind": "text", "text": "Bot gave "},
                            _icon("Brick"),
                            {"kind": "text", "text": " and got "},
                            _icon("Wool"),
                            {"kind": "text", "text": " from Guest"},
                        ]
                    },
                ]
            if answered and later_roll:
                events = [
                    *events,
                    {"tokens": [{"kind": "text", "text": "B rolled "}, _icon("dice_1"), _icon("dice_4")]},
                    {"tokens": [{"kind": "text", "text": "Guest got "}, _icon("Grain")]},
                ]
            if answered and monopoly:
                events = [
                    *events,
                    {"tokens": [{"kind": "text", "text": "Bot used Monopoly "}, _icon("Monopoly")]},
                    {"tokens": [{"kind": "text", "text": "Bot stole 2 "}, _icon("brick")]},
                ]
            if answered and theft:
                events = [
                    *events,
                    {"tokens": [
                        {"kind": "text", "text": "Bot stole "}, _icon("Brick"),
                        {"kind": "text", "text": " from you"},
                    ]},
                ]
            prompt = "B's Turn" if later_roll else "Bot's Turn"
            if theft:
                prompt = "Bot is Selecting Who to Rob"
            offers = (offer,) if still_visible else ()
            if mode == "beside wildcard":
                offers = (replace(offer, row_id="wildcard", receive_any=1), *offers)
            turn_color = "red" if not answered else "orange" if later_roll else "blue"
            if answered and other_respondent:
                prompt, turn_color = "B Answering Trade", "orange"
            if answered and next_offer:
                offers = (*offers, replace(
                    offer, row_id="row-24", replies=(("icon_check", reply_point), ("icon_x", (580, 260))),
                ))
                prompt, turn_color = "Answer Trade", "red"
            return CanvasLedger(
                prompt if answered else "Answer Trade",
                turn_color,
                (19, 18, 18, 18 if answered and later_roll else 19, 19),
                25,
                players,
                hand,
                ZERO,
                feed=normalize_snapshot(events),
                offers=offers,
            )

        def click(self, x, y):
            assert not self.clicks
            assert (x, y) == ((580, 220) if rejects else reply_point)
            click_times.append(now)
            self.clicks += 1

    class Policy:
        def act(self, view):
            assert view.context.offer.proposer == 1
            if mode == "wildcard declined":
                return Action("REJECT_TRADE", offer_id=view.context.offer.offer_id)
            assert view.context.offer.give == give
            assert view.context.offer.receive == receive
            assert {a.kind for a in view.legal_actions} == {"ACCEPT_TRADE", "REJECT_TRADE"}
            return Action(action_kind, offer_id=view.context.offer.offer_id)

    transport = Transport()
    if attached:
        def read_frame():
            read_times.append(now)
            return transport.read_ledger(), []

        transport._check = lambda: None
        transport.page = SimpleNamespace(evaluate=lambda _: True)
        transport.read_attached_frame = read_frame
        transport.input_pause = lambda: wait(0.4)
        monkeypatch.setattr(attached_frames, "read_attached_position", lambda _: position)
        monkeypatch.setattr(attached_frames, "monotonic", lambda: now)
        monkeypatch.setattr(attached_frames, "sleep", wait)
        reader = attached_frames.AttachedFrames(transport, 0, normal=True, action_pause=1)
    else:
        monkeypatch.setattr(canvas_opening, "read_canvas_position", lambda _: position)
        reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    if mode == "unacknowledged":
        monkeypatch.setattr(canvas_opening, "monotonic", lambda: now)
    policy = reader.with_policy(Policy())
    executor = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        **({"wait": wait, "max_captures": 20} if attached or mode == "unacknowledged" else {}),
    )
    outcome = executor.play_action(policy)
    assert outcome.status == ("committed" if mode.startswith("settled") else "pending"), outcome.reason
    if mode.startswith("settled"):
        assert outcome.observation.hand == after_trade
        if monopoly:
            assert outcome.observation.events[-1].kind == "MONOPOLY_TRANSFER"
            assert outcome.observation.events[-1].resource == "BRICK"
        if theft:
            assert outcome.observation.events[-1].kind == "STEAL"
            assert outcome.observation.events[-1].recipient == 0
    else:
        assert outcome.observation is None
    if mode == "unacknowledged":
        assert outcome.reason == "Rejection acknowledgement did not appear"
        assert 0.50 <= now - click_times[0] <= 0.56
    if other_respondent or mode in ("reject control cleared", "attached rejection", "next offer appears"):
        assert outcome.evidence == ("reject control cleared on the same offer",)
    elif mode == "next offer after accept":
        assert outcome.evidence == ("accept control cleared on the same offer",)
    if attached:
        (click_at,) = click_times
        assert click_at == pytest.approx(read_times[0])
        assert read_times[-1] == pytest.approx(click_at)
    reader.after_action(outcome)
    next_frame = executor.observe()
    new_view = next_frame.capture.observation
    if next_offer:
        assert set(new_view.legal_actions) == {
            Action("ACCEPT_TRADE", offer_id="row-24"), Action("REJECT_TRADE", offer_id="row-24"),
        }
        assert next_frame.stages[0].control.control.row_id == "row-24"
    else:
        assert new_view.context.actor == (2 if later_roll or other_respondent else 1)
        assert not new_view.legal_actions
    assert transport.clicks == 1


@pytest.mark.parametrize(
    "scenario",
    [
        "posted", "posted retained", "paid", "expired", "expired close", "closed on submit",
        "expired with gain", "next turn after submit", "same turn after submit", "play resumed with draft",
        "wrong receipt", "unacknowledged", "unfunded", "attached edits", "clipped", "changed hand",
        "wildcard prefill", "wildcard blank", "wildcard paid", "visible revised row", "existing revised row",
    ],
)
def test_counteroffer_uses_the_original_row_and_a_fresh_directed_receipt(monkeypatch, scenario):
    from catan_bot.adapters.colonist.canvas_counter import WILDCARD_DRAFT_CARD
    from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer

    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    position = CanvasPosition(board, vertices, edges, ((0, "red", 1),), (), 0)
    wood, brick, two_brick = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0), (0, 2, 0, 0, 0)
    wool = (0, 0, 1, 0, 0)
    pencil, add_brick, submit = (450, 220), (115, 475), (425, 538)
    close = (425, 575)
    remove_wool, add_wood = (125, 102), (125, 642)
    remove_wildcard = (145, 102)
    wildcard = scenario.startswith("wildcard")
    unfunded = scenario in ("unfunded", "attached edits", "clipped", "changed hand")
    counter_receive = brick if unfunded or wildcard else two_brick
    original_payment = wool if unfunded else wood
    visual_only = scenario in ("visible revised row", "existing revised row")
    retained = scenario == "posted retained" or visual_only
    can_close_expired = scenario in ("expired close", "expired with gain")
    after_submit = scenario in ("next turn after submit", "same turn after submit")
    resume_with_draft = scenario == "play resumed with draft"
    if scenario == "wildcard prefill":
        clicks = (pencil, remove_wildcard, add_brick, submit)
        draft_gives = (wood, wood, wood)
    elif scenario in ("unfunded", "attached edits", "changed hand"):
        clicks = (pencil, remove_wool, add_wood, submit)
        draft_gives = (wool, ZERO, wood)
    elif scenario == "clipped":
        clicks = (pencil, add_wood, submit)
        draft_gives = (ZERO, wood)
    elif scenario == "closed on submit" or resume_with_draft:
        clicks = (pencil, add_brick, submit, close)
        draft_gives = (wood, wood, wood)
    else:
        clicks = (pencil, add_brick, close if can_close_expired else submit)
        draft_gives = (wood, wood)
    initial_feed = [
        *_TRAIL,
        {"tokens": [
            {"kind": "text", "text": "Bot rolled "}, _icon("dice_2"), _icon("dice_4"),
        ]},
    ]
    now = 0.0
    click_times = []

    def wait(seconds):
        nonlocal now
        now += seconds

    class Transport:
        clicks = 0

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            closed = self.clicks == len(clicks) and (can_close_expired or scenario == "closed on submit")
            submitted = self.clicks >= len(clicks)
            posted = submitted and not (
                closed or resume_with_draft or after_submit or visual_only or scenario == "unacknowledged"
            )
            paid = posted and scenario in ("paid", "wildcard paid")
            gained = scenario == "expired with gain" and self.clicks >= 2
            next_turn = gained or submitted and scenario == "next turn after submit"
            parent = CanvasOffer(
                "blue", ZERO if wildcard else brick, original_payment, (), "row-23", recipient="red",
                replies=(("icon_x", (590, 220)),) if unfunded else (
                    ("icon_check", (635, 220)), ("icon_x", (590, 220))
                ), counter=pencil, give_any=int(wildcard),
            )
            players = (
                CanvasPlayer("red", True, 1, sum(counter_receive) if paid else 2 if gained else 1, 0, 0, 0, "Guest"),
                CanvasPlayer("blue", False, 0, 3 - sum(counter_receive) if paid else 2, 0, 0, 0, "Bot"),
                CanvasPlayer("orange", False, 0, 0, 0, 0, 0, "B"),
                CanvasPlayer("green", False, 0, 0, 0, 0, 0, "C"),
            )
            composer = None
            if 0 < self.clicks < len(clicks):
                shows_placeholder = scenario == "wildcard prefill" and self.clicks == 1
                adding = (2 if scenario == "wildcard prefill" else 1)
                draft_receive = (ZERO if self.clicks <= adding else brick) if wildcard else (
                    brick if unfunded or self.clicks == 1 else two_brick
                )
                composer = CanvasComposer(
                    draft_gives[self.clicks - 1],
                    draft_receive,
                    ((0, add_wood),), ((1, add_brick),), ((2, remove_wool),),
                    receive_draft=((WILDCARD_DRAFT_CARD, remove_wildcard),) if shows_placeholder else (),
                    receive_any=int(shows_placeholder),
                )
            if retained and self.clicks == len(clicks):
                composer = CanvasComposer(wood, counter_receive, (), ())
            rejected = self.clicks >= 3 and scenario == "closed on submit"
            resumed = resume_with_draft and self.clicks >= 3
            expired = (
                rejected or resumed or after_submit and submitted
                or self.clicks >= 2 and (can_close_expired or scenario == "expired")
            )
            feed = initial_feed
            if posted:
                recipient = "B" if scenario == "wrong receipt" else "Bot"
                feed = [*feed, {"tokens": [
                    {"kind": "text", "text": f"Guest  proposed counter offer to  {recipient} , offering "},
                    _icon("Lumber"),
                    {"kind": "text", "text": " for "},
                    *(_icon("Brick") for _ in range(counter_receive[1])),
                ]}]
            if paid:
                feed = [*feed, {"tokens": [
                    {"kind": "text", "text": "Bot gave "},
                    *(_icon("Brick") for _ in range(counter_receive[1])),
                    {"kind": "text", "text": " and got "},
                    _icon("Lumber"),
                    {"kind": "text", "text": " from Guest"},
                ]}]
            if after_submit and submitted:
                roller = "B" if next_turn else "Bot"
                feed = [*feed, {"tokens": [
                    {"kind": "text", "text": f"{roller} rolled "}, _icon("dice_2"), _icon("dice_5"),
                ]}]
            if gained:
                feed = [*feed, {"tokens": [
                    {"kind": "text", "text": "Guest got "}, _icon("Lumber"),
                ]}]
            unreserved = None
            hand = counter_receive if paid else (2, 0, 0, 0, 0) if gained else wood
            if composer is not None and composer.give == wool:
                hand = None
                unreserved = brick if scenario == "changed hand" else wood
            toolbar = (CanvasButton("icon_trade_opponents_check", submit),)
            if rejected or resumed or expired and can_close_expired:
                toolbar += (CanvasButton("icon_x", close, control_id="action-button-trade"),)
            if retained and self.clicks == len(clicks):
                toolbar += (CanvasButton("icon_x", close, control_id="action-button-trade"),)
            offers = () if expired or paid else (parent,)
            if visual_only and (submitted or scenario == "existing revised row"):
                offers += (CanvasOffer(
                    "blue", counter_receive, wood, (), "row-24", recipient="red",
                    replies=(("icon_x", (590, 300)),),
                ),)
            return CanvasLedger(
                "B's Turn" if next_turn else "Bot's Turn" if paid or closed or resumed else "Answer Trade",
                "orange" if next_turn else "blue" if paid or closed or resumed else "red",
                (17 if gained else 18, 17, 19, 19, 19), 25, players, hand, ZERO,
                toolbar=toolbar,
                composer=composer, feed=normalize_snapshot(feed),
                offers=offers,
                unreserved_hand=unreserved,
                counter_closed=rejected,
            )

        def click(self, x, y):
            assert (x, y) == (*clicks, close)[self.clicks]
            click_times.append(now)
            self.clicks += 1

    class Policy:
        def act(self, view):
            offer = view.context.offer
            decision = (
                "ACCEPT_TRADE"
                if (offer.give, offer.receive) == (counter_receive, wood)
                else "REJECT_TRADE"
            )
            return Action(decision, offer_id=offer.offer_id)

    transport = Transport()
    if scenario == "attached edits":
        transport._check = lambda: None
        transport.page = SimpleNamespace(evaluate=lambda _: True)
        transport.read_attached_frame = lambda: (transport.read_ledger(), [])
        transport.input_pause = lambda: wait(0.4)
        monkeypatch.setattr(attached_frames, "read_attached_position", lambda _: position)
        monkeypatch.setattr(attached_frames, "monotonic", lambda: now)
        monkeypatch.setattr(attached_frames, "sleep", wait)
        reader = attached_frames.AttachedFrames(transport, 0, normal=True, action_pause=1)
    else:
        monkeypatch.setattr(canvas_opening, "read_canvas_position", lambda _: position)
        reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    if scenario == "unacknowledged":
        monkeypatch.setattr(canvas_opening, "monotonic", lambda: now)
    policy = reader.with_policy(Policy())
    executor = StagedBrowserAdapter(
        transport=reader, reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True, enabled=True, max_captures=25 if scenario == "unacknowledged" else 12,
        poll_interval=0.1 if scenario == "unacknowledged" else 0, wait=wait,
    )
    outcome = executor.play_action(policy)
    assert outcome.action == Action(
        "COUNTER_TRADE", partner=1, give=wood, receive=counter_receive, offer_id="row-23"
    )
    if scenario in (
        "posted", "posted retained", "paid", "unfunded", "attached edits", "clipped", "expired close",
        "closed on submit", "expired with gain", "next turn after submit", "unacknowledged", "play resumed with draft",
        "wildcard prefill", "wildcard blank", "wildcard paid", "visible revised row",
    ):
        assert outcome.status == ("committed" if scenario.endswith("paid") else "pending"), outcome.reason
        assert transport.clicks == len(clicks)
        if scenario.endswith("paid"):
            assert outcome.observation.hand == counter_receive
        else:
            assert outcome.observation is None
        if scenario in ("wildcard prefill", "wildcard blank"):
            assert outcome.evidence == ("verified directed counteroffer receipt",)
        if scenario == "visible revised row":
            assert outcome.evidence == ("visible revised row matches the submitted counteroffer",)
        if can_close_expired or resume_with_draft or scenario in ("closed on submit", "next turn after submit"):
            assert "expired without a verified counteroffer" in outcome.reason
        if scenario == "unacknowledged":
            assert outcome.reason == "Counteroffer acknowledgement did not appear"
            assert outcome.evidence == ()
            assert now - click_times[-1] >= 1
        reader.after_action(outcome)
        if retained:
            assert transport.clicks == len(clicks) + 1
        observed = executor.observe().capture.observation
        assert not observed.legal_actions
        if scenario == "expired with gain":
            assert observed.context.actor == 2
            assert observed.hand == (2, 0, 0, 0, 0)
        if scenario == "next turn after submit":
            assert observed.context.actor == 2
        if scenario == "attached edits":
            assert click_times == pytest.approx([0.5, 0.7, 0.9, 1.1])
        assert not executor.needs_review
    else:
        assert outcome.status == "ambiguous"
        assert transport.clicks == {
            "expired": 2, "wrong receipt": 3, "changed hand": 1, "same turn after submit": 3,
            "existing revised row": 3,
        }[scenario]
        assert executor.needs_review


def test_counteroffer_removes_cards_from_the_prefill_before_confirming():
    from catan_bot.adapters.colonist.canvas_counter import counter_contents, counter_stage
    from catan_bot.contracts import TradeOffer

    brick, wool = (0, 1, 0, 0, 0), (0, 0, 1, 0, 0)
    two_wool = (0, 0, 2, 0, 0)
    parent = TradeOffer("row-7", 1, 0, brick, two_wool)
    action = Action("COUNTER_TRADE", partner=1, offer_id=parent.offer_id, give=wool, receive=brick)
    remove_wool, confirm = (75, 230), (190, 230)
    composer = CanvasComposer(two_wool, brick, (), (), give_draft=((2, remove_wool),))
    initial = counter_contents(composer)
    assert counter_stage(composer, confirm, initial, action, 0) == remove_wool
    assert counter_stage(replace(composer, give=wool), confirm, initial, action, 1) == confirm


@pytest.mark.parametrize("kind", ["BUILD_SETTLEMENT", "BUILD_CITY"])
@pytest.mark.parametrize("interruption", ["none", "tool dismissed", "input blocked"])
def test_paid_build_uses_its_own_tool_and_verifies_the_exact_piece(monkeypatch, kind, interruption):
    from catan_bot.consequences import PUBLIC_BUILD_COSTS

    board = BoardSpec.standard()
    edge = len(board.edges) - 1
    upgrading = kind == "BUILD_CITY"
    target = 0 if upgrading else board.edges[edge][0]
    goal = Action(kind, target=target)
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    position = CanvasPosition(board, vertices, edges, ((0, "red", 1),), ((edge, "red"),), 0)
    placed = ((0, "red", 2),) if upgrading else (*position.buildings, (target, "red", 1))
    cost = PUBLIC_BUILD_COSTS[kind]
    point = (vertices[target][0], vertices[target][1] + 4)
    tool = (480, 600)
    now = 0.0

    def wait(seconds):
        nonlocal now
        now += seconds

    class Transport:
        stage = 0
        tool_clicks = 0
        tool_reads = 0
        blocked = 0
        page = SimpleNamespace(evaluate=lambda _: True)

        def _check(self):
            return "https://colonist.io"

        def input_pause(self):
            pass

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            if interruption == "tool dismissed" and self.stage == 1 and self.tool_clicks == 1:
                self.tool_reads += 1
                if self.tool_reads == 2:
                    self.stage = 0
            committed = self.stage == 2
            hand = ZERO if committed else cost
            players = (
                CanvasPlayer("red", True, 2 if committed else 1, sum(hand), 0, 0, 1),
                *(
                    CanvasPlayer(color, False, 0, 0, 0, 0, 0)
                    for color in ("blue", "orange", "green")
                ),
            )
            if upgrading:
                enabled = CanvasButton("city_red", tool, 3 if committed else 4)
                prompt = "Build City"
            else:
                enabled = CanvasButton("settlement_red", tool, 3 if committed else 4)
                prompt = "Build Settlement"
            return CanvasLedger(
                prompt if self.stage == 1 else "Your Turn",
                "red",
                tuple(19 - n for n in hand),
                25,
                players,
                hand,
                ZERO,
                (enabled,),
            )

        def read_attached_frame(self):
            return self.read_ledger(), []

        def click(self, x, y):
            if self.stage == 0:
                assert (x, y) == tool
                self.tool_clicks += 1
            else:
                assert self.stage == 1
                assert x == point[0] and abs(y - point[1]) < 1
                if interruption == "input blocked" and not self.blocked:
                    self.blocked += 1
                    raise InputNotDispatched("the browser reconnected before placing the piece")
            self.stage += 1

    transport = Transport()

    def read_position(_):
        return replace(position, buildings=placed) if transport.stage == 2 else position

    if interruption != "none":
        from catan_bot.adapters.colonist import staged_execution

        monkeypatch.setattr(attached_frames, "read_attached_position", read_position)
        monkeypatch.setattr(staged_execution, "time", SimpleNamespace(monotonic=lambda: now))
        reader = attached_frames.AttachedFrames(transport, 0, normal=True)
    else:
        monkeypatch.setattr(canvas_opening, "read_canvas_position", read_position)
        reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        max_captures=16,
        persistent_actions=interruption != "none",
        poll_interval=1,
        wait=wait,
    )

    class Policy:
        def act(self, view):
            assert goal in view.legal_actions
            return goal

    outcome = adapter.play_action(Policy())
    assert outcome.status == "committed", outcome.reason
    assert outcome.observation.hand == ZERO
    assert transport.stage == 2
    assert transport.tool_clicks == (2 if interruption == "tool dismissed" else 1)
    assert transport.blocked == int(interruption == "input blocked")


@pytest.mark.parametrize("safe_target", (None, 3, 18))
def test_robber_policy_skips_self_only_hex_when_a_legal_move_spares_our_production(safe_target):
    board = BoardSpec.standard()
    self_only = Action("MOVE_ROBBER", target=2)
    shared = Action("MOVE_ROBBER", target=1, partner=1)
    options = (self_only, shared)
    if safe_target is not None:
        safe = Action("MOVE_ROBBER", target=safe_target, partner=2 if safe_target == 18 else None)
        options = (self_only, safe, shared)
    view = Observation(
        player_id=0, board=board, rules=RulesConfig.standard(),
        context=DecisionContext("MOVE_ROBBER", 0, 0, 1),
        players=(), hand=ZERO, development=ZERO,
        buildings=(Building(8, 0), Building(12, 0), Building(6, 1), Building(43, 2)),
        roads=(), robber_tile=0, legal_actions=options,
    )
    seen = []

    def act(decision):
        seen.append(decision.legal_actions)
        return decision.legal_actions[0]

    selected = CanvasMarket(SimpleNamespace(act=act)).act(view)
    expected = options if safe_target is None else options[1:]
    assert selected == expected[0]
    assert seen == [expected]
    assert view.legal_actions == options


@pytest.mark.parametrize("board_masked", [False, True])
@pytest.mark.parametrize("steal_in_feed", [False, True])
def test_multi_victim_robber_confirms_the_policy_selected_bot(monkeypatch, board_masked, steal_in_feed):
    from catan_bot.adapters.colonist.canvas_ledger import CanvasRobbery

    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    target_tile = 1
    position = CanvasPosition(
        board,
        vertices,
        edges,
        (
            (board.tile_vertices[target_tile][0], "blue", 1),
            (board.tile_vertices[target_tile][3], "orange", 1),
        ),
        (),
        0,
        tuple((180 + i * 15, 300) for i in range(len(board.tiles))),
    )
    target = Action("MOVE_ROBBER", target=target_tile, partner=1)
    tile = board.tiles[target_tile]
    terrain = ("lumber", "brick", "wool", "grain", "ore")[RESOURCES.index(tile.resource)]
    destination, confirm = position.robber_targets[target_tile], (195, 262)
    blue, orange, steal = (80, 560), (135, 560), (205, 560)

    class Transport:
        stage = 0
        board_masked = False

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            settled = self.stage == 4
            players = (
                CanvasPlayer("red", True, 0, int(settled), 0, 0, 0, "Guest"),
                CanvasPlayer("blue", False, 1, int(not settled), 0, 0, 0, "Blue"),
                CanvasPlayer("orange", False, 1, 1, 0, 0, 0, "Orange"),
                CanvasPlayer("green", False, 0, 0, 0, 0, 0, "Green"),
            )
            prompt = (
                "Your Turn"
                if settled
                else "Select Player to Rob"
                if self.stage >= 2
                else "Place Robber"
            )
            dialog = (
                CanvasRobbery(
                    (("blue", blue, self.stage == 3), ("orange", orange, False)),
                    steal if self.stage == 3 else None,
                )
                if prompt == "Select Player to Rob"
                else None
            )
            log = list(_TRAIL)
            if self.stage >= 2 and board_masked:
                log.append({"tokens": [
                    {"kind": "text", "text": "Guest moved Robber "}, _icon("robber"),
                    {"kind": "text", "text": " to "},
                    _icon(f"prob_{tile.number}"), _icon(f"{terrain} tile"),
                ]})
            if settled and steal_in_feed:
                log.append({"tokens": [
                    {"kind": "text", "text": "You stole "}, _icon("Brick"),
                    {"kind": "text", "text": " from Blue"},
                ]})
            return CanvasLedger(
                prompt,
                "red",
                (19, 18, 18, 19, 19),
                25,
                players,
                (0, 1, 0, 0, 0) if settled else ZERO,
                ZERO,
                feed=normalize_snapshot(log),
                robbery=dialog,
            )

        def click(self, x, y):
            assert (x, y) == (destination, confirm, blue, steal)[self.stage]
            self.stage += 1

    class Policy:
        def act(self, view):
            assert target in view.legal_actions
            assert replace(target, partner=2) in view.legal_actions
            return target

    transport = Transport()
    def read_position(_):
        if transport.stage == 4:
            return replace(position, robber_tile=target_tile)
        if transport.board_masked and transport.stage == 0:
            return replace(position, buildings=position.buildings[:1])
        return position

    monkeypatch.setattr(canvas_opening, "read_canvas_position", read_position)
    monkeypatch.setattr(canvas_opening, "_preview", lambda *_: (target, confirm))
    monkeypatch.setattr(
        canvas_opening, "locate_canvas_robber", lambda *_: None if board_masked else target_tile
    )
    reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    if board_masked:
        reader.read(reader.screenshot())
        transport.board_masked = True
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
    )
    result = adapter.play_action(Policy())
    assert result.status == "committed", result.reason
    assert result.observation.robber_tile == target_tile
    assert result.observation.hand == (0, 1, 0, 0, 0)
    assert transport.stage == 4


@pytest.mark.parametrize("followed_by_robbery", [False, True])
@pytest.mark.parametrize("roll_visible", [False, True])
def test_discard_stages_policy_choices_only_committing_at_the_check(
    monkeypatch, followed_by_robbery, roll_visible,
):
    from catan_bot.adapters.colonist.canvas_ledger import CanvasDiscard

    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    position = CanvasPosition(
        board,
        vertices,
        edges,
        (),
        (),
        0,
        tuple((180 + i * 15, 300) for i in range(len(board.tiles))),
    )
    before, after = (3, 0, 0, 2, 3), (1, 0, 0, 2, 1)
    wood, ore, submit = (122, 530), (172, 530), (190, 492)
    feed = [
        *_TRAIL,
        {
            "tokens": [
                {"kind": "text", "text": "blue rolled " if followed_by_robbery else "Guest rolled "},
                _icon("dice_1"),
                _icon("dice_6"),
            ]
        },
    ]
    if not roll_visible:
        feed = _TRAIL

    class Transport:
        stage = 0

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            confirmed = self.stage == 5
            selected = (min(2, self.stage), 0, 0, 0, max(self.stage - 2, 0))
            panel = (
                CanvasDiscard(
                    4,
                    selected,
                    ((0, wood), (4, ore)),
                    submit if self.stage == 4 else None,
                )
                if not confirmed
                else None
            )
            stolen = confirmed and followed_by_robbery
            hand = (0, 0, 0, 2, 1) if stolen else after if confirmed else before
            players = (
                CanvasPlayer("red", True, 0, sum(hand), 0, 0, 0, "Guest"),
                *(
                    CanvasPlayer(c, False, 0, int(stolen and c == "blue") + ((8 if self.stage < 3 else 4) if c == "green" else 0), 0, 0, 0, c)
                    for c in ("blue", "orange", "green")
                ),
            )
            log = feed
            if confirmed:
                log = [
                    *log,
                    {
                        "tokens": [
                            {"kind": "text", "text": "Guest discarded "},
                            _icon("Lumber"),
                            _icon("Lumber"),
                            _icon("Ore"),
                            _icon("Ore"),
                        ]
                    },
                ]
            if stolen:
                log.append({
                    "tokens": [
                        {"kind": "text", "text": "blue"},
                        {"kind": "text", "text": " stole "},
                        _icon("Lumber"),
                        {"kind": "text", "text": " from you"},
                    ],
                })
            return CanvasLedger(
                "Roll Dice" if stolen else "Place Robber" if confirmed else "Select Cards to Discard",
                "red",
                tuple(19 - n - ((2 if self.stage < 3 else 1) if i < 4 else 0) for i, n in enumerate(after if confirmed else before)),
                25,
                players,
                hand,
                ZERO,
                feed=normalize_snapshot(log),
                discard=panel,
            )

        def click(self, x, y):
            assert (x, y) == (wood, wood, ore, ore, submit)[self.stage]
            self.stage += 1

    class Policy:
        def act(self, view):
            assert view.context.kind == "DISCARD"
            remaining = view.context.discard_remaining
            assert sum(view.hand) == 4 + remaining
            return Action("DISCARD_RESOURCE", resource="WOOD" if remaining >= 3 else "ORE")

    transport = Transport()
    monkeypatch.setattr(canvas_opening, "read_canvas_position", lambda _: position)
    reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    policy = reader.with_policy(Policy())
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        max_captures=14,
    )
    outcome = adapter.play_action(policy)
    assert outcome.status == "committed", outcome.reason
    assert outcome.observation.hand == ((0, 0, 0, 2, 1) if followed_by_robbery else after)
    assert transport.stage == 5
