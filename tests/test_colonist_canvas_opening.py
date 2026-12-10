from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.colonist import canvas_opening
from catan_bot.adapters.colonist.canvas_board import CanvasPosition
from catan_bot.adapters.colonist.canvas_ledger import CanvasButton, CanvasComposer, CanvasLedger, CanvasPlayer
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.adapters.colonist.staged_execution import StagedBrowserAdapter
from catan_bot.board import BoardSpec
from catan_bot.contracts import Action


def test_small_inventory_animation_does_not_hide_an_exact_trade_draft():
    give, receive = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0)
    composer = CanvasComposer(give, receive, ((0, (26, 630)),), ())
    before = CanvasLedger("Your Turn", "red", (19,) * 5, 25, (), composer=composer)
    moved = replace(composer, give_buttons=((0, (26, 633)),))
    assert canvas_opening._same_capture(before, replace(before, composer=moved))
    assert not canvas_opening._same_capture(
        before, replace(before, composer=replace(moved, receive=give))
    )
    assert not canvas_opening._same_capture(
        before, replace(before, composer=replace(moved, give_buttons=((0, (26, 638)),)))
    )


@pytest.mark.parametrize("kind,target", [("BUILD_SETTLEMENT", 0), ("BUILD_ROAD", 0)])
@pytest.mark.parametrize("notice_during_preview", [False, True])
def test_shared_executor_confirms_the_exact_canvas_placement(
    monkeypatch, kind, target, notice_during_preview
):
    board = BoardSpec.standard()
    vertices = tuple((260 + 40 * x, 260 + 23 * y) for x, y in board.vertices)
    edges = tuple(
        tuple((a + b) / 2 for a, b in zip(vertices[u], vertices[v], strict=True))
        for u, v in board.edges
    )
    building = ((0, "red", 1),)
    after_settlement = kind == "BUILD_SETTLEMENT"
    initial = CanvasPosition(board, vertices, edges, () if after_settlement else building, ())
    following = CanvasPosition(
        board,
        vertices,
        edges,
        building,
        () if after_settlement else ((0, "red"),),
    )
    no_cards = (0, 0, 0, 0, 0)
    points = vertices if after_settlement else edges
    x, anchor = points[target]
    y = round(anchor + 4)
    confirm_y = y - (38 if after_settlement else 40)
    goal = Action(kind, target=target)

    class Transport:
        def __init__(self):
            self.clicks = 0

        def screenshot(self):
            image = Image.new("RGB", (680, 680), (43, 92, 149))
            if self.clicks == 1:
                draw = ImageDraw.Draw(image)
                outline = (204, 209, 210) if after_settlement else "white"
                draw.ellipse((x - 9, y - 9, x + 9, y + 9), outline=outline, width=3)
                draw.rectangle(
                    (x - 17, confirm_y - 17, x + 17, confirm_y + 17),
                    fill=(110, 187, 208),
                    outline="white",
                )
                draw.rectangle((x - 4, confirm_y - 4, x + 4, confirm_y + 4), fill="red")
            with BytesIO() as buffer:
                image.save(buffer, format="PNG")
                return buffer.getvalue()

        def read_ledger(self):
            points = 0 if after_settlement and self.clicks < 2 else 1
            own = CanvasPlayer(
                "red", True, points, 0, 0, 0, int(self.clicks == 2 and not after_settlement)
            )
            others = tuple(
                CanvasPlayer(color, False, 0, 0, 0, 0, 0) for color in ("blue", "orange", "green")
            )
            if after_settlement:
                prompt = "Place Road" if self.clicks == 2 else "Place Settlement"
                color = "red"
            else:
                prompt = "Bot is Placing Settlement" if self.clicks == 2 else "Place Road"
                color = "blue" if self.clicks == 2 else "red"
            notices = []
            if notice_during_preview and self.clicks >= 1:
                notices.append({"tokens": [{"kind": "text", "text": "Guest has reconnected"}]})
            return CanvasLedger(
                prompt, color, (19,) * 5, 25, (own, *others), no_cards,
                toolbar=(CanvasButton("preview", (10, 10)),) if notices else (),
                feed=normalize_snapshot(notices),
            )

        def click(self, px, py):
            assert round(px) == x
            assert abs(py - (y if self.clicks == 0 else confirm_y)) < 2
            self.clicks += 1

    transport = Transport()
    monkeypatch.setattr(
        canvas_opening,
        "read_canvas_position",
        lambda _: following if transport.clicks == 2 else initial,
    )
    opening = canvas_opening.OpeningFrames(transport, 0, normal=notice_during_preview)
    adapter = StagedBrowserAdapter(
        transport=opening,
        reader=opening,
        calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
        enabled=True,
        authorized=True,
    )

    class Policy:
        def act(self, view):
            assert goal in view.legal_actions
            assert view.context.kind == (
                "BUILD_INITIAL_SETTLEMENT" if after_settlement else "BUILD_INITIAL_ROAD"
            )
            return goal

    result = adapter.play_action(Policy())
    assert result.status == "committed", result.reason
    assert transport.clicks == 2
