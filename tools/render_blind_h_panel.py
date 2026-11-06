"""Render only the sealed public A/B choices for an H pilot board review."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from tools.render_opening_case import _FILLS, _PLAYERS, _digest

_PACKET_KEYS = {
    "format",
    "role",
    "manifest_sha256",
    "source_public_root_pairs_sha256",
    "review_prompt",
    "cases",
}
_CASE_KEYS = {
    "case_token",
    "public_observation",
    "public_observation_sha256",
    "ordered_menu_sha256",
    "options",
}
_SHORT = dict(zip(RESOURCES, ("Wd", "Br", "Sh", "Wh", "Or"), strict=True))


def _validated_cases(packet: dict):
    if (
        type(packet) is not dict
        or set(packet) != _PACKET_KEYS
        or packet["format"] != "second-settlement-h-blind-packet/1"
        or packet["role"] != "H_PILOT"
        or type(packet["review_prompt"]) is not str
        or type(packet["cases"]) is not list
        or any(
            type(packet[key]) is not str or re.fullmatch(r"[0-9a-f]{64}", packet[key]) is None
            for key in ("manifest_sha256", "source_public_root_pairs_sha256")
        )
    ):
        raise ValueError("blind H review packet has unexpected fields or identity")
    seen = set()
    cases = []
    for case in packet["cases"]:
        if type(case) is not dict or set(case) != _CASE_KEYS:
            raise ValueError("blind H review case has unexpected fields")
        token = case["case_token"]
        body = case["public_observation"]
        options = case["options"]
        if (
            type(token) is not str
            or re.fullmatch(r"[0-9a-f]{24}", token) is None
            or token in seen
            or type(body) is not dict
            or _digest(body) != case["public_observation_sha256"]
            or _digest(body.get("legal_actions")) != case["ordered_menu_sha256"]
            or type(options) is not dict
            or set(options) != {"A", "B"}
            or any(type(index) is not int for index in options.values())
        ):
            raise ValueError("blind H review public observation/menu digest differs")
        view = view_from_dict(
            {"format": "colonist-rl.observation", "version": 1, "observation": body}
        )
        if (
            _digest(asdict(view)) != _digest(body)
            or view.context.kind != "BUILD_INITIAL_SETTLEMENT"
            or sum(building.owner == view.player_id for building in view.buildings) != 1
            or len(set(options.values())) != 2
            or any(index not in range(len(view.legal_actions)) for index in options.values())
            or any(
                view.legal_actions[index].kind != "BUILD_SETTLEMENT"
                or view.legal_actions[index].target is None
                for index in options.values()
            )
        ):
            raise ValueError("blind H review options are not exact public second settlements")
        seen.add(token)
        cases.append((token, view, options))
    return cases


def _board_svg(view, options: dict[str, int]) -> str:
    vertices = view.board.vertices
    scale = 32.0
    min_x = min(point[0] for point in vertices)
    max_x = max(point[0] for point in vertices)
    min_y = min(point[1] for point in vertices)
    max_y = max(point[1] for point in vertices)
    width = (max_x - min_x) * scale + 100
    height = (max_y - min_y) * scale + 100

    def xy(vertex):
        x, y = vertices[vertex]
        return 50 + (x - min_x) * scale, 50 + (y - min_y) * scale

    board = []
    for tile, corners in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        points = [xy(vertex) for vertex in corners]
        polygon = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        cx = sum(x for x, _ in points) / len(points)
        cy = sum(y for _, y in points) / len(points)
        board.append(
            f'<polygon points="{polygon}" fill="{_FILLS[tile.resource]}" '
            'stroke="#f8f7f2" stroke-width="3"/>'
        )
        board.append(
            f'<text x="{cx:.1f}" y="{cy - 10:.1f}" text-anchor="middle" '
            f'class="tile-name">{html.escape(tile.resource.title())}</text>'
        )
        board.append(
            f'<text x="{cx:.1f}" y="{cy + 15:.1f}" text-anchor="middle" '
            f'class="tile-number">{tile.number or "·"}</text>'
        )
        if tile.id == view.robber_tile:
            board.append(
                f'<text x="{cx:.1f}" y="{cy + 37:.1f}" text-anchor="middle" class="robber">R</text>'
            )
    for road in view.roads:
        a, b = view.board.edges[road.edge]
        x1, y1 = xy(a)
        x2, y2 = xy(b)
        board.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{_PLAYERS[road.owner]}" stroke-width="9" stroke-linecap="round"/>'
        )
    for building in view.buildings:
        x, y = xy(building.vertex)
        board.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" '
            f'fill="{_PLAYERS[building.owner]}" stroke="#fff" stroke-width="3"/>'
        )
        board.append(
            f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" '
            f'class="building">{building.owner + 1}{"C" if building.level == 2 else ""}</text>'
        )
    for letter, index in options.items():
        target = view.legal_actions[index].target
        x, y = xy(target)
        board.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="19" fill="#fff" '
            f'stroke="{"#355bb4" if letter == "A" else "#c16b35"}" stroke-width="5"/>'
        )
        board.append(
            f'<text x="{x:.1f}" y="{y + 5:.1f}" text-anchor="middle" '
            f'class="option-label">{letter}</text>'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height:.1f}" '
        'role="img" aria-label="Catan board with two public settlement options">'
        + "".join(board)
        + "</svg>"
    )


def _option_row(view, letter: str, index: int) -> str:
    target = view.legal_actions[index].target
    pips = {resource: 0 for resource in RESOURCES}
    cards = {resource: 0 for resource in RESOURCES}
    for tile, corners in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if target in corners and tile.resource in pips:
            pips[tile.resource] += max(0, 6 - abs(7 - tile.number))
            cards[tile.resource] += 1
    pip_text = " · ".join(f"{_SHORT[r]} {n}" for r, n in pips.items() if n) or "none"
    card_text = " · ".join(f"{_SHORT[r]} {n}" for r, n in cards.items() if n) or "none"
    ports = [
        f"{_SHORT[port.resource] + ' ' if port.resource else ''}{port.ratio}:1"
        for port in view.board.ports
        if target in port.vertices
    ]
    port_text = " · ".join(ports) or "none"
    return (
        f"<tr><th>Option {letter}</th><td>{index}</td><td>{target}</td>"
        f"<td>{pip_text}</td><td>{card_text}</td><td>{port_text}</td></tr>"
    )


def render_packet(packet: dict) -> str:
    """Draw all changed roots without reading role outcomes or actor labels."""
    cases = _validated_cases(packet)
    sections = []
    for token, view, options in cases:
        rows = "".join(_option_row(view, letter, index) for letter, index in options.items())
        sections.append(
            f'<section id="case-{token}"><h2>Case {token}</h2>'
            + _board_svg(view, options)
            + "<table><thead><tr><th>Option</th><th>Menu index</th><th>Vertex</th>"
            "<th>Local pips</th><th>Starting cards</th><th>Port</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>"
        )
    if not sections:
        sections.append("<p>No changed settlement choices are in this packet.</p>")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Blind Catan opening review</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;background:#f6f5f0;color:#22313b;margin:24px}}
h1{{font-size:1.5rem}}section{{margin:24px 0 40px;padding:20px;background:#fff;border:1px solid #d9e0df;border-radius:10px}}
svg{{display:block;width:min(100%,700px);height:auto;background:#e8eef0;border:1px solid #ccd8dc;border-radius:10px}}
.tile-name{{fill:#172b2d;font-size:12px;font-weight:650;paint-order:stroke;stroke:#f5f3eb;stroke-width:2px}}
.tile-number{{fill:#172b2d;font-size:23px;font-weight:800;paint-order:stroke;stroke:#f5f3eb;stroke-width:3px}}
.robber{{fill:#32383b;font-size:16px;font-weight:900}}.building{{fill:#fff;font-size:10px;font-weight:800}}
.option-label{{fill:#172c38;font-size:16px;font-weight:850;pointer-events:none}}
table{{border-collapse:collapse;font-size:13px;margin-top:16px}}th,td{{border:1px solid #ccd4d6;padding:7px 9px;text-align:left}}
</style></head><body>
<h1>Blind public opening review</h1><p>{html.escape(packet["review_prompt"])}</p>
{"".join(sections)}</body></html>"""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--packet-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if re.fullmatch(r"[0-9a-f]{64}", args.packet_sha256) is None:
        parser.error("packet SHA-256 must be a lowercase digest")
    source = args.packet.read_bytes()
    if hashlib.sha256(source).hexdigest() != args.packet_sha256:
        raise ValueError("blind H packet SHA-256 differs from supplied digest")
    packet = json.loads(source)
    page = render_packet(packet)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(page)


if __name__ == "__main__":
    main()
