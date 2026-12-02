"""Draw a blind, public-only second-settlement review from one frozen case.

The page contains the current board, exact candidate sites, and public features.
It never reads sampled worlds, game results, model labels, or private state.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.second_settlement_outcome import public_features

_SHORT = ("Wd", "Br", "Sh", "Wh", "Or")
_FILLS = {
    "WOOD": "#5c916d",
    "BRICK": "#c67560",
    "SHEEP": "#9cbe7a",
    "WHEAT": "#d8b85c",
    "ORE": "#8b9bae",
    "DESERT": "#d2bfa5",
}
_PLAYERS = ("#3759a8", "#c55351", "#d59628", "#568c70")


def _digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _valid_case(receipt: dict, chosen_index: int | None):
    if type(receipt) is not dict or receipt.get("format") != "second-settlement-case/1":
        raise ValueError("expected one frozen public second-settlement case")
    body = receipt.get("public_observation")
    if type(body) is not dict or _digest(body) != receipt.get("public_observation_sha256"):
        raise ValueError("public observation digest mismatch")
    if _digest(body.get("legal_actions")) != receipt.get("ordered_menu_sha256"):
        raise ValueError("public legal-menu digest mismatch")
    if _digest(receipt.get("public_prefix")) != receipt.get("public_prefix_sha256"):
        raise ValueError("public visible-prefix digest mismatch")
    if _digest(receipt.get("candidate_features")) != receipt.get("candidate_features_sha256"):
        raise ValueError("public candidate-feature digest mismatch")
    try:
        view = view_from_dict(
            {"format": "colonist-rl.observation", "version": 1, "observation": body}
        )
    except Exception as exc:
        raise ValueError("public observation cannot be decoded") from exc
    indices = receipt.get("candidate_indices")
    raw = receipt.get("raw_index")
    if (
        type(indices) is not list
        or not 1 <= len(indices) <= 5
        or any(
            type(index) is not int or index not in range(len(view.legal_actions))
            for index in indices
        )
        or len(set(indices)) != len(indices)
        or type(raw) is not int
        or indices[0] != raw
        or (
            chosen_index is not None
            and (type(chosen_index) is not int or chosen_index not in indices)
        )
    ):
        raise ValueError("raw/chosen action must be an exact frozen candidate")
    if view.context.kind != "BUILD_INITIAL_SETTLEMENT" or view.player_id != receipt.get(
        "focal_seat"
    ):
        raise ValueError("public case is not the focal second settlement")
    features = receipt.get("candidate_features")
    if type(features) is not list or len(features) != len(indices):
        raise ValueError("public candidate features are incomplete")
    for index, stored in zip(indices, features, strict=True):
        action = view.legal_actions[index]
        if action.kind != "BUILD_SETTLEMENT" or action.target is None:
            raise ValueError("frozen candidate is not a legal settlement site")
        if tuple(stored) != public_features(view, action):
            raise ValueError("public candidate features differ from the exact legal action")
    return view, indices, raw


def _row(
    label: str, index: int, target: int, values: list[float], *, raw: bool, chosen: bool
) -> str:
    pips = " · ".join(
        f"{name} {int(value)}" for name, value in zip(_SHORT, values[:5], strict=True)
    )
    start = (
        " · ".join(
            f"{name} {int(value)}"
            for name, value in zip(_SHORT, values[10:15], strict=True)
            if value
        )
        or "none"
    )
    ports = (
        " · ".join(
            f"{name} {int(value)}:1"
            for name, value in zip(_SHORT, values[25:30], strict=True)
            if value < 4
        )
        or "none"
    )
    flags = " ".join(name for name, enabled in (("Raw", raw), ("Chosen", chosen)) if enabled)
    return (
        f'<tr><th scope="row">{label}</th><td>{index}</td><td>{target}</td>'
        f"<td>{pips}</td><td>{start}</td><td>{ports}</td>"
        f"<td>{values[50]:.1f}</td><td>{values[52]:.1f}</td><td>{flags}</td></tr>"
    )


def render_case(receipt: dict, *, chosen_index: int | None = None) -> str:
    """Render one immutable public packet with a caller-supplied candidate choice."""
    view, indices, raw = _valid_case(receipt, chosen_index)
    vertices = view.board.vertices
    scale = 33.0
    min_x = min(point[0] for point in vertices)
    max_x = max(point[0] for point in vertices)
    min_y = min(point[1] for point in vertices)
    max_y = max(point[1] for point in vertices)
    board_width = (max_x - min_x) * scale + 100
    board_height = (max_y - min_y) * scale + 100
    width = board_width
    height = board_height

    def xy(vertex: int) -> tuple[float, float]:
        x, y = vertices[vertex]
        return (50 + (x - min_x) * scale, 50 + (y - min_y) * scale)

    board = []
    for tile, corners in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        points = [xy(vertex) for vertex in corners]
        polygon = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        cx = sum(x for x, _ in points) / 6
        cy = sum(y for _, y in points) / 6
        fill = _FILLS[tile.resource]
        board.append(
            f'<polygon points="{polygon}" fill="{fill}" stroke="#f8f7f2" stroke-width="3"/>'
        )
        board.append(
            f'<text x="{cx:.1f}" y="{cy - 10:.1f}" text-anchor="middle" class="tile-name">'
            f"{html.escape(tile.resource.title())}</text>"
        )
        board.append(
            f'<text x="{cx:.1f}" y="{cy + 15:.1f}" text-anchor="middle" class="tile-number">'
            f"{tile.number or '·'}</text>"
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
        color = _PLAYERS[building.owner]
        board.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{color}" '
            f'stroke="#fff" stroke-width="3"/>'
        )
        board.append(
            f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" class="building">'
            f"{building.owner + 1}{'C' if building.level == 2 else ''}</text>"
        )
    for letter, index in zip("ABCDE", indices, strict=True):
        target = view.legal_actions[index].target
        x, y = xy(target)
        selected = index == chosen_index
        baseline = index == raw
        classes = (
            "candidate-marker" + (" raw" if baseline else "") + (" chosen" if selected else "")
        )
        border = "#d38912" if selected else "#234ca3" if baseline else "#26343b"
        board.append(
            f'<circle class="{classes}" data-action-index="{index}" cx="{x:.1f}" '
            f'cy="{y:.1f}" r="18" fill="#fff" stroke="{border}" stroke-width="5"/>'
        )
        board.append(
            f'<text x="{x:.1f}" y="{y + 5:.1f}" text-anchor="middle" class="candidate-label">'
            f"{letter}</text>"
        )
    rows = [
        _row(
            letter,
            index,
            view.legal_actions[index].target,
            values,
            raw=index == raw,
            chosen=index == chosen_index,
        )
        for letter, index, values in zip(
            "ABCDE", indices, receipt["candidate_features"], strict=True
        )
    ]
    title = (
        f"Board {receipt['board_seed']} · seat {view.player_id + 1} · "
        f"public version {view.context.version}"
    )
    svg = "".join(board)
    table = "".join(rows)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;background:#f6f5f0;color:#23313a;margin:24px}}
h1{{font-size:1.5rem;margin-bottom:4px}}p{{margin-top:4px;color:#465966}}
svg{{display:block;width:min(100%,680px);height:auto;background:#e7eef0;border:1px solid #ccd8dc;border-radius:12px}}
.tile-name{{fill:#172b2d;font-size:12px;font-weight:650;paint-order:stroke;stroke:#f5f3eb;stroke-width:2px}}
.tile-number{{fill:#172b2d;font-size:23px;font-weight:800;paint-order:stroke;stroke:#f5f3eb;stroke-width:3px}}
.robber{{fill:#32383b;font-size:16px;font-weight:900}}.building{{fill:#fff;font-size:10px;font-weight:800}}
.candidate-label{{fill:#172c38;font-size:16px;font-weight:850;pointer-events:none}}
table{{border-collapse:collapse;background:#fff;font-size:13px;margin-top:18px;max-width:100%}}
th,td{{border:1px solid #ccd4d6;padding:7px 9px;vertical-align:top}}th{{background:#eef3f3;text-align:left}}
caption{{text-align:left;font-weight:700;font-size:16px;padding:0 0 8px}}
.note{{font-size:13px;color:#52646c}}
</style></head><body>
<h1>Blind public opening review</h1><p>{html.escape(title)}</p>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} {height:.1f}" role="img" aria-label="Public Catan board and second settlement candidates">{svg}</svg>
<table><caption>Candidate facts at the decision</caption><thead><tr><th>Site</th><th>Action</th><th>Vertex</th><th>Local pips</th><th>Starting cards</th><th>Owned ports</th><th>H score</th><th>Reachable expansion</th><th>Role</th></tr></thead><tbody>{table}</tbody></table>
<p class="note">Raw and Chosen are policy choices. The page contains public geometry and features only; no game results are loaded.</p>
</body></html>"""


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--case-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chosen-index", type=int)
    args = parser.parse_args(argv)
    if re.fullmatch(r"[0-9a-f]{64}", args.case_sha256) is None:
        parser.error("case SHA-256 must be a lowercase digest")
    source = args.case.read_bytes()
    if hashlib.sha256(source).hexdigest() != args.case_sha256:
        raise ValueError("frozen public case file digest mismatch")
    receipt = json.loads(source)
    page = render_case(receipt, chosen_index=args.chosen_index)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(page)


if __name__ == "__main__":
    main()
