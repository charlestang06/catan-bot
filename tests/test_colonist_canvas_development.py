from dataclasses import replace
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.colonist import canvas_opening
from catan_bot.adapters.colonist.canvas_board import CanvasPosition
from catan_bot.adapters.colonist.canvas_development import CARD_INDEX, CARD_TITLES, DevelopmentTurn
from catan_bot.adapters.colonist.canvas_ledger import CanvasDevelopment, CanvasLedger, CanvasPlayer
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.adapters.colonist.staged_execution import StagedBrowserAdapter
from catan_bot.board import BoardSpec
from catan_bot.contracts import ZERO, Action, VisibleEvent
from catan_bot.settlement_sites import connectable_road_edges


@pytest.mark.parametrize("opens_on_click", [True, False])
@pytest.mark.parametrize(
    ("kind", "road_stock", "plenty_bank"),
    [
        ("PLAY_YEAR_OF_PLENTY", 0, (19, 0, 1, 19, 19)),
        ("PLAY_YEAR_OF_PLENTY", 0, (0, 0, 1, 0, 0)),
        ("PLAY_YEAR_OF_PLENTY", 0, (19, 0, 2, 19, 19)),
        ("PLENTY_WITHOUT_FEED", 0, (19, 0, 1, 19, 19)),
        ("PLENTY_WITH_HIDDEN_BANK", 0, (18, 2, 2, 19, 18)),
        ("PLAY_MONOPOLY", 0, None),
        ("PLAY_KNIGHT_CARD", 0, None),
        ("KNIGHT_WITHOUT_FEED", 0, None),
        ("PLAY_ROAD_BUILDING", 1, None),
        ("PLAY_ROAD_BUILDING", 2, None),
        ("ROAD_BUILDING_WITHOUT_FEED", 2, None),
    ],
)
def test_development_dialog_consumes_the_card_and_applies_only_verified_choices(
    monkeypatch,
    kind,
    road_stock,
    plenty_bank,
    opens_on_click,
):
    missing_receipt = kind.endswith("_WITHOUT_FEED")
    hidden_bank = kind == "PLENTY_WITH_HIDDEN_BANK"
    if kind == "KNIGHT_WITHOUT_FEED":
        kind = "PLAY_KNIGHT_CARD"
    if kind == "PLENTY_WITHOUT_FEED" or hidden_bank:
        kind = "PLAY_YEAR_OF_PLENTY"
    if kind == "ROAD_BUILDING_WITHOUT_FEED":
        kind = "PLAY_ROAD_BUILDING"
    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    prior = tuple((edge, "red") for edge in range(15 - road_stock)) if road_stock else ()
    position = CanvasPosition(
        board,
        vertices,
        edges,
        ((0, "red", 1),),
        prior,
        0,
        tuple((180 + i * 15, 300) for i in range(len(board.tiles))),
    )
    prior_bank = plenty_bank if plenty_bank is not None else (19,) * 5
    received = ZERO
    if plenty_bank is not None:
        wool = plenty_bank[2]
        received = (int(sum(plenty_bank) > 1 and wool == 1), 0, wool, 0, 0)
    stock = tuple(n - taken for n, taken in zip(prior_bank, received, strict=True))
    if hidden_bank:
        # A revised estimate can move one card between types without changing the total.
        stock = (stock[0], stock[1] - 1, stock[2] + 1, stock[3], stock[4])
    living_rivals = 95 - sum(prior_bank)
    if kind == "PLAY_YEAR_OF_PLENTY":
        if received[0]:
            action, resource_order = Action(kind, resource="WOOD", second_resource="SHEEP"), (0, 2)
        elif received[2] == 2:
            action, resource_order = Action(kind, resource="SHEEP", second_resource="SHEEP"), (2, 2)
        else:
            action, resource_order = Action(kind, resource="SHEEP"), (2,)
    elif kind == "PLAY_MONOPOLY":
        action, resource_order = Action(kind, resource="ORE"), (4,)
    else:
        action, resource_order = Action(kind), ()
    tools = ((CARD_INDEX[kind], (200, 620)),)
    selectors = tuple((i, (80 + i * 28, 490)) for i in range(5))
    check = (240, 540)
    prior_feed = [{"tokens": [{"kind": "text", "text": "Guest placed a Road"}]}]
    card_receipt = normalize_snapshot(
        [
            *prior_feed,
            {
                "tokens": [
                    {"kind": "text", "text": f"Guest used {CARD_TITLES[kind]} "},
                    {"kind": "icon", "alt": CARD_TITLES[kind]},
                ],
            }
        ]
    )

    class Transport:
        def __init__(self):
            self.opened = False
            self.focused = False
            self.consumed = False
            self.picks = []
            self.roads = list(prior)
            self.lagged_roads = None

        def screenshot(self):
            with BytesIO() as buffer:
                Image.new("RGB", (680, 680), (43, 92, 149)).save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            free = min(2, road_stock) - (len(self.roads) - len(prior)) if self.consumed else 0
            prompt = "Roll Dice"
            if self.consumed and kind == "PLAY_KNIGHT_CARD":
                prompt = "Place Robber"
            elif free:
                prompt = f"Place {free} Road" + ("s" if free == 2 else "")
            dialog = None
            if self.opened and not self.consumed:
                picks = tuple(self.picks.count(i) for i in range(5))
                dialog = CanvasDevelopment(
                    CARD_TITLES[kind],
                    picks,
                    selectors,
                    check if len(self.picks) == len(resource_order) else None,
                )
            hand = received if self.consumed else ZERO
            players = (
                CanvasPlayer(
                    "red",
                    True,
                    1,
                    sum(hand),
                    int(not self.consumed),
                    int(self.consumed and kind == "PLAY_KNIGHT_CARD"),
                    0,
                    "Guest",
                ),
                CanvasPlayer("blue", False, 0, living_rivals, 0, 0, 0, "Blue"),
                CanvasPlayer("orange", False, 0, 0, 0, 0, 0, "Orange"),
                CanvasPlayer("green", False, 0, 0, 0, 0, 0, "Green"),
            )
            return CanvasLedger(
                prompt,
                "red",
                stock if self.consumed else prior_bank,
                24,
                players,
                hand,
                tuple(int(i == CARD_INDEX[kind] and not self.consumed) for i in range(5)),
                roll=(580, 560) if prompt == "Roll Dice" else None,
                feed=card_receipt if self.consumed and not missing_receipt
                else normalize_snapshot(prior_feed),
                card_tools=tools if not self.consumed else (),
                card_dialog=dialog,
                bank_visible=not hidden_bank,
            )

        def drag(self, x, y, end_x, end_y):
            assert self.focused and not self.opened
            assert (x, y) == tools[0][1]
            assert (end_x, end_y) == position.robber_targets[len(board.tiles) // 2]
            self.opened = True

        def click(self, x, y):
            if not self.focused:
                assert (x, y) == tools[0][1]
                self.focused = True
                self.opened = opens_on_click
                return
            if self.consumed:
                matching = next(
                    edge
                    for edge, (px, py) in enumerate(position.edge_points)
                    if px == x and abs(py + 4 - y) < 1
                )
                assert matching not in {edge for edge, _ in self.roads}
                self.lagged_roads = tuple(self.roads)
                self.roads.append((matching, "red"))
            elif len(self.picks) == len(resource_order):
                assert (x, y) == check
                self.consumed = True
            else:
                next_pick = resource_order[len(self.picks)]
                assert (x, y) == selectors[next_pick][1]
                self.picks.append(next_pick)

    transport = Transport()

    def read_position(_):
        roads = transport.lagged_roads
        transport.lagged_roads = None
        return replace(position, roads=tuple(transport.roads) if roads is None else roads)

    monkeypatch.setattr(canvas_opening, "read_canvas_position", read_position)
    reader = canvas_opening.OpeningFrames(transport, 0, normal=True)
    if hidden_bank:
        monkeypatch.setattr(reader.stock, "observe", lambda ledger, *_args, **_kwargs: ledger)
    adapter = StagedBrowserAdapter(
        transport=reader,
        reader=reader,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        authorized=True,
        enabled=True,
        max_captures=18,
    )

    class Policy:
        def act(self, view):
            assert action in view.legal_actions
            evidence = reader.development_audit()
            assert kind in evidence["visible_card_controls"]
            assert evidence["fresh"] == ZERO
            assert evidence["last_played"] is None
            if kind == "PLAY_YEAR_OF_PLENTY":
                assert not any(
                    a.kind == kind
                    and (
                        (prior_bank[1] == 0 and "BRICK" in (a.resource, a.second_resource))
                        or (
                            prior_bank[2] < 2
                            and a.resource == "SHEEP"
                            and a.second_resource == "SHEEP"
                        )
                    )
                    for a in view.legal_actions
                )
            return action

    result = adapter.play_action(Policy())
    assert result.status == "committed", result.reason
    assert result.observation.hand == received
    assert result.observation.development == ZERO
    assert result.observation.context.has_played_development_card
    assert reader.development_audit()["last_played"] == kind
    assert not result.observation.context.has_rolled
    if kind == "PLAY_KNIGHT_CARD":
        assert result.observation.context.kind == "MOVE_ROBBER"
        assert {a.kind for a in result.observation.legal_actions} == {"MOVE_ROBBER"}
    if kind == "PLAY_ROAD_BUILDING":
        for remaining in range(road_stock, 0, -1):
            view = adapter.observe().capture.observation
            assert view.context.free_roads == remaining
            assert tuple(a.target for a in view.legal_actions) == connectable_road_edges(
                board,
                view.buildings,
                view.roads,
                0,
            )
            first = view.legal_actions[0]
            step = adapter.play_action(
                type("RoadPolicy", (), {"act": lambda _, __, selected=first: selected})()
            )
            assert step.status == "committed", step.reason
            assert step.observation.hand == ZERO
        assert adapter.observe().capture.observation.legal_actions == (Action("ROLL"),)


@pytest.mark.parametrize("visible_opponent_turn", [False, True])
def test_only_older_cards_are_playable_once_per_turn(visible_opponent_turn):
    from types import SimpleNamespace

    memory = DevelopmentTurn()
    context = SimpleNamespace(
        actor=0,
        turn_owner=0,
        kind="PLAY_TURN",
        free_roads=0,
        version=3,
        has_rolled=True,
    )
    before = SimpleNamespace(player_id=0, development=ZERO, context=context, events=())
    drawn = SimpleNamespace(
        player_id=0,
        development=(1, 0, 0, 0, 0),
        context=context,
        events=(),
    )
    ledger = SimpleNamespace(
        prompt="Your Turn",
        card_dialog=None,
        discard=None,
        composer=None,
        card_tools=((0, (1, 2)),),
    )
    memory.bought(before, drawn)
    assert memory.menu(drawn, ledger) == ()

    def cross_turn(version):
        if visible_opponent_turn:
            context.turn_owner = 1
            memory.advance(drawn)
            context.turn_owner = 0
        else:
            drawn.events = (*drawn.events, VisibleEvent(version, "DICE_ROLL", actor=1, count=9))

    cross_turn(4)
    memory.advance(drawn)
    assert memory.menu(drawn, ledger) == ((Action("PLAY_KNIGHT_CARD"), (1, 2)),)
    context.version = 5
    context.has_rolled = False
    memory.played("PLAY_KNIGHT_CARD", drawn, drawn)
    assert memory.menu(drawn, ledger) == ()

    context.has_rolled = True
    drawn.events = (*drawn.events, VisibleEvent(6, "DICE_ROLL", actor=0, count=8))
    memory.advance(drawn)
    assert memory.menu(drawn, ledger) == ()

    cross_turn(7)
    memory.advance(drawn)
    assert memory.menu(drawn, ledger) == ((Action("PLAY_KNIGHT_CARD"), (1, 2)),)
def test_resume_recovers_only_provably_old_cards():
    view = SimpleNamespace(
        player_id=0, development=(2, 0, 0, 1, 0),
        context=SimpleNamespace(has_rolled=True, version=8),
    )
    events = (VisibleEvent(3, "DICE_ROLL", actor=1), VisibleEvent(6, "DICE_ROLL", actor=0))
    turn = DevelopmentTurn()
    turn.resume(view, events[1:])
    assert turn.fresh == view.development

    turn.resume(view, (*events, VisibleEvent(7, "BUY_DEVELOPMENT_CARD", actor=0, count=1)))
    assert turn.fresh == (1, 0, 0, 1, 0)

    pre_roll_play = VisibleEvent(4, "PLAY_KNIGHT_CARD", actor=0)
    turn.resume(view, (events[0], pre_roll_play, events[1]))
    assert turn.last_use == "PLAY_KNIGHT_CARD"
