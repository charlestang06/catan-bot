import json
from pathlib import Path

import pytest

from catan_bot.adapters.colonist.canvas_board import read_canvas_board, read_canvas_position
from catan_bot.adapters.errors import PerceptionError

_ARCHIVE = Path(__file__).resolve().parents[1] / "docs/assets/colonist-edge-cases-2026-12-08"


def test_road_building_frame_matches_the_annotated_board():
    screenshot = _ARCHIVE / "road-04-first-edge-committed.jpg"
    expected = json.loads(screenshot.with_suffix(".annotation.json").read_text())
    observation = expected["observation"]["observation"]
    frame = read_canvas_position(screenshot.read_bytes())

    assert [(tile.q, tile.r, tile.resource, tile.number) for tile in frame.board.tiles] == [
        (tile["q"], tile["r"], tile["resource"], tile["number"])
        for tile in observation["board"]["tiles"]
    ]
    assert [(port.vertices, port.resource, port.ratio) for port in frame.board.ports] == [
        (tuple(port["vertices"]), port["resource"], port["ratio"])
        for port in observation["board"]["ports"]
    ]
    colors = ("red", "blue", "orange", "green")
    assert frame.buildings == tuple(
        (p["vertex"], colors[p["owner"]], p["level"]) for p in observation["buildings"]
    )
    assert frame.roads == tuple((p["edge"], colors[p["owner"]]) for p in observation["roads"])
    assert frame.robber_tile == observation["robber_tile"]


def test_harbor_and_tokens_on_a_different_board_at_a_smaller_scale():
    frame = (_ARCHIVE / "port-01-grain-harbor-built.jpg").read_bytes()
    board = read_canvas_board(frame)

    assert tuple(tile.number for tile in board.tiles) == (
        10,
        9,
        12,
        8,
        5,
        6,
        11,
        3,
        4,
        11,
        3,
        4,
        6,
        9,
        10,
        8,
        2,
        5,
        0,
    )
    assert tuple(port.resource for port in board.ports) == (
        None,
        None,
        None,
        "SHEEP",
        "WHEAT",
        "ORE",
        None,
        "WOOD",
        "BRICK",
    )
    position = read_canvas_position(frame)
    assert (46, "red", 1) in position.buildings
    assert len(position.buildings) == 9


def test_live_paid_road_junction_is_not_an_extra_settlement():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-road-junction.jpg"
    position = read_canvas_position(screenshot.read_bytes())
    assert tuple(vertex for vertex, color, _ in position.buildings if color == "red") == (8, 29)
    assert tuple(edge for edge, color in position.roads if color == "red") == (13, 14, 37)
    assert position.robber_tile == 11


def test_live_city_and_three_road_junction_have_distinct_shapes():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-city-junction.jpg"
    position = read_canvas_position(screenshot.read_bytes())
    assert tuple((vertex, level) for vertex, color, level in position.buildings if color == "red") == (
        (8, 2), (12, 1), (29, 1)
    )
    assert tuple(edge for edge, color in position.roads if color == "red") == (13, 14, 24, 37)


def test_live_city_color_can_have_narrow_wings():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-bot-city.jpg"
    frame = read_canvas_position(screenshot.read_bytes())
    assert [(vertex, color) for vertex, color, level in frame.buildings if level == 2] == [
        (8, "red"), (43, "green")
    ]


def test_live_opening_selection_preserves_terrain_and_robber():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-selection.jpg"
    position = read_canvas_position(screenshot.read_bytes())
    assert [position.board.tiles[i].resource for i in (8, 9, 13)] == ["BRICK", "WHEAT", "WOOD"]
    assert position.robber_tile == 4


def test_live_trade_overlay_can_mask_a_harbor_but_pieces_are_reread():
    fixtures = Path(__file__).with_name("fixtures")
    original = read_canvas_position((fixtures / "colonist-live-road-junction.jpg").read_bytes())
    overlay = (fixtures / "colonist-live-trade-overlay.jpg").read_bytes()
    with pytest.raises(PerceptionError, match="harbor marker"):
        read_canvas_position(overlay)

    current = read_canvas_position(overlay, known_board=original.board)
    assert current.board.ports == original.board.ports
    assert len(current.board.ports) == 9
    assert current.robber_tile == 18
    assert current.robber_tile != original.robber_tile
    assert (12, "red", 1) in current.buildings
    assert tuple(edge for edge, color in current.roads if color == "red") == (13, 14, 37)
    unrelated = read_canvas_board((_ARCHIVE / "port-01-grain-harbor-built.jpg").read_bytes())
    with pytest.raises(PerceptionError, match="differ from the verified board"):
        read_canvas_position(overlay, known_board=unrelated)


def test_live_resize_preserves_the_verified_board_when_two_numerals_are_unreadable():
    fixtures = Path(__file__).with_name("fixtures")
    original = read_canvas_position((fixtures / "colonist-live-road-junction.jpg").read_bytes())
    resized = (fixtures / "colonist-live-small-board.png").read_bytes()
    with pytest.raises(PerceptionError, match="number tokens"):
        read_canvas_position(resized)

    current = read_canvas_position(resized, known_board=original.board)
    assert current.board == original.board
    assert current.robber_tile == 11
    assert current.vertex_points != original.vertex_points
    assert (8, "red", 2) in current.buildings


def test_live_robber_does_not_look_like_an_extra_road():
    fixtures = Path(__file__).with_name("fixtures")
    before = read_canvas_position((fixtures / "colonist-live-road-junction.jpg").read_bytes())
    screenshot = (fixtures / "colonist-live-robber-road.jpg").read_bytes()
    frame = read_canvas_position(screenshot, known_board=before.board)
    assert frame.robber_tile == 8
    assert tuple(edge for edge, color in frame.roads if color == "red") == (
        7, 11, 13, 14, 15, 24, 37,
    )


def test_live_production_glow_does_not_hide_the_settlement_roof():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-production-marker.jpg"
    frame = read_canvas_position(screenshot.read_bytes())
    assert [(vertex, level) for vertex, color, level in frame.buildings if color == "red"] == [
        (30, 1), (42, 1),
    ]


def test_live_city_does_not_hide_the_more_distinct_robber():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-city-and-robber.jpg"
    frame = read_canvas_position(screenshot.read_bytes())
    assert (42, "red", 2) in frame.buildings
    assert frame.robber_tile == 1


def test_live_robber_rises_before_a_destination_is_chosen():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-raised-robber.jpg"
    frame = read_canvas_position(screenshot.read_bytes())
    assert frame.robber_tile == 1
    assert [edge for edge, color in frame.roads if color == "red"] == [37, 55]


def test_live_robber_prompt_can_partially_obscure_three_verified_numbers():
    fixtures = Path(__file__).with_name("fixtures")
    original = read_canvas_position((fixtures / "colonist-live-city-and-robber.jpg").read_bytes())
    screenshot = (fixtures / "colonist-live-three-unclear-tokens.png").read_bytes()
    with pytest.raises(PerceptionError, match="number tokens"):
        read_canvas_position(screenshot)
    frame = read_canvas_position(screenshot, known_board=original.board)
    assert frame.board == original.board
    assert frame.robber_tile == 11
    assert (30, "red", 2) in frame.buildings


def test_live_coastal_settlement_beside_two_roads_is_not_a_city():
    screenshot = Path(__file__).with_name("fixtures") / "colonist-live-coastal-settlement.jpg"
    frame = read_canvas_position(screenshot.read_bytes())
    assert (36, "blue", 1) in frame.buildings
    assert (14, "green", 2) in frame.buildings


def test_rejects_unusable_screenshot():
    with pytest.raises(PerceptionError, match="valid screenshot"):
        read_canvas_position(b"no image")
