"""Recover the standard board lattice and terrain from rendered Colonist pixels."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from io import BytesIO
from itertools import combinations
from math import sqrt

import numpy as np
from PIL import Image

from ...board import BoardSpec, Port
from ...contracts import RESOURCES
from ..errors import PerceptionError
from ._canvas_digits import TOKEN_PROTOTYPES

BASE_HEXES = tuple((q, r) for r in range(-2, 3) for q in range(max(-2, -r - 2), min(2, -r + 2) + 1))
_ROW_HEIGHT = sqrt(3) / 2
_HEX_OFFSETS = np.array([(q + r / 2, r * _ROW_HEIGHT) for q, r in BASE_HEXES])
_TERRAINS = (*RESOURCES, "DESERT")
_TERRAIN_RGB = (
    (70, 147, 68),
    (209, 108, 59),
    (152, 179, 57),
    (232, 188, 73),
    (166, 171, 166),
    (207, 197, 144),
)
_TERRAIN_PALETTES = np.array((_TERRAIN_RGB, np.array(_TERRAIN_RGB) * 0.82))
_TERRAIN_COUNTS = dict(zip(_TERRAINS, (4, 3, 4, 4, 3, 1), strict=True))
_TOKENS = Counter((2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12))
_NUMBERS = np.array(tuple(TOKEN_PROTOTYPES))
_ASPECTS = np.array([aspect for rows in TOKEN_PROTOTYPES.values() for aspect, _ in rows])
_INK = np.array(
    [
        [int(digit, 16) / 15 for digit in feature]
        for rows in TOKEN_PROTOTYPES.values()
        for _, feature in rows
    ]
)
_STARTS = np.cumsum([0, *(len(rows) for rows in TOKEN_PROTOTYPES.values())])[:-1]
# The official Classic base layout's harbor edges in BASE_HEXES order.
# We verify all nine markers before assigning any discounts.
_HARBOR_EDGES = (
    (0, 5),
    (6, 7),
    (12, 22),
    (35, 36),
    (45, 46),
    (50, 51),
    (48, 49),
    (26, 40),
    (16, 17),
)
_HARBOR_RGB = (
    (76, 149, 73),
    (202, 119, 76),
    (154, 177, 88),
    (221, 177, 74),
    (184, 188, 182),
    (84, 122, 211),
)
_HARBOR_RESOURCES = (*RESOURCES, None)


@dataclass(frozen=True)
class CanvasTerrain:
    """Axial-order terrain and number-token centers in screenshot pixels."""

    pitch: float
    token_centers: tuple[tuple[float, float], ...]
    resources: tuple[str, ...]


@dataclass(frozen=True)
class CanvasTiles:
    """Verified terrain and number tokens. Ports and pieces require separate evidence."""

    terrain: CanvasTerrain
    numbers: tuple[int, ...]

    def board(self) -> BoardSpec:
        return BoardSpec.from_hexes(BASE_HEXES, self.terrain.resources, self.numbers)


@dataclass(frozen=True)
class CanvasPosition:
    """Read the visible board without assigning player IDs to piece colors."""

    board: BoardSpec
    vertex_points: tuple[tuple[float, float], ...]
    edge_points: tuple[tuple[float, float], ...]
    buildings: tuple[tuple[int, str, int], ...]
    roads: tuple[tuple[int, str], ...]
    robber_tile: int | None = None
    robber_targets: tuple[tuple[float, float], ...] = ()


def _regions(mask):
    """Group bright horizontal runs into connected regions and report their bounds."""
    parents = []
    boxes = []
    previous = []

    def root(label):
        while parents[label] != label:
            parents[label] = parents[parents[label]]
            label = parents[label]
        return label

    for y, row in enumerate(mask):
        bounds = np.flatnonzero(np.diff(row.astype(np.int8), prepend=0, append=0))
        current = []
        first = 0
        for left, right in bounds.reshape(-1, 2):
            while first < len(previous) and previous[first][1] < left:
                first += 1
            label = len(parents)
            parents.append(label)
            boxes.append((left, y, right, y + 1, right - left))
            for index in range(first, len(previous)):
                start, _, old = previous[index]
                if start > right:
                    break
                parents[root(old)] = label
            current.append((left, right, label))
        previous = current

    regions = {}
    for label, (left, top, right, bottom, area) in enumerate(boxes):
        key = root(label)
        if key in regions:
            l, t, r, b, a = regions[key]
            left, top, right, bottom, area = (
                min(l, left),
                min(t, top),
                max(r, right),
                max(b, bottom),
                a + area,
            )
        regions[key] = left, top, right, bottom, area
    return regions.values()


def _lattice(rgb):
    bright = (rgb.min(axis=2) >= 191) & (np.ptp(rgb, axis=2) < 43)
    candidates = []
    for left, top, right, bottom, area in _regions(bright):
        width, height = right - left, bottom - top
        if 14 <= width <= 100 and 0.84 <= width / height <= 1.22 and area >= 0.58 * width * height:
            candidates.append(((left + right) / 2, (top + bottom) / 2, (width + height) / 2))
    if not 13 <= len(candidates) <= 150:
        raise PerceptionError("could not isolate a standard board's number markers")

    data = np.array(sorted(candidates))
    best = (12, 0)
    fit = None
    for left, right in combinations(data, 2):
        pitch = right[0] - left[0]
        if (
            not 2.33 < pitch / left[2] < 3.2
            or abs(left[1] - right[1]) > pitch * 0.06
            or abs(left[2] - right[2]) > pitch * 0.07
        ):
            continue
        relevant = data[abs(data[:, 2] - left[2]) < pitch * 0.09, :2]
        for origin in left[:2] - _HEX_OFFSETS * pitch:
            points = origin + _HEX_OFFSETS * pitch
            errors = ((points[:, None] - relevant[None, :]) ** 2).sum(axis=2)
            matches = errors.argmin(axis=1)
            distances = errors.min(axis=1)
            hit = distances < (pitch * 0.125) ** 2
            score = (hit.sum(), -distances[hit].sum() / pitch**2)
            if score <= best:
                continue
            best = score
            fit = (_HEX_OFFSETS[hit], relevant[matches[hit]])

    if fit is None:
        raise PerceptionError("could not fit the five-row standard board lattice")
    offsets, matches = fit
    # One common pitch on both axes, with separate horizontal and vertical offsets.
    centered = offsets - offsets.mean(axis=0)
    pitch = float((centered * matches).sum() / (centered**2).sum())
    origin = (matches - offsets * pitch).mean(axis=0)
    return pitch, origin + _HEX_OFFSETS * pitch


def _terrain(rgb, x, y, pitch):
    top, bottom = round(y - 0.35 * pitch), round(y - 0.12 * pitch)
    samples = []
    for offset in (-0.27, 0.27):
        left = round(x + (offset - 0.06) * pitch)
        right = round(x + (offset + 0.06) * pitch)
        if not (0 <= left < right <= rgb.shape[1] and 0 <= top < bottom <= rgb.shape[0]):
            raise PerceptionError("board terrain extends off the screenshot")
        samples.append(np.median(rgb[top:bottom, left:right], axis=(0, 1)))
    # A robber or piece can mask one side. A selection dims its adjacent tiles.
    distances = np.linalg.norm(
        np.array(samples)[:, None, None] - _TERRAIN_PALETTES, axis=-1
    ).min(axis=(0, 1))
    nearest = distances.argmin()
    if distances[nearest] > 26:
        raise PerceptionError("board terrain colors are outside the supported palette")
    return _TERRAINS[nearest]


def _pixels(screenshot):
    try:
        with Image.open(BytesIO(screenshot)) as image:
            return np.asarray(image.convert("RGB"))
    except OSError as error:
        raise PerceptionError("Colonist screen reader requires a valid screenshot") from error


def _read_terrain(rgb):
    pitch, points = _lattice(rgb)
    resources = tuple(_terrain(rgb, x, y, pitch) for x, y in points)
    if Counter(resources) != _TERRAIN_COUNTS:
        raise PerceptionError("terrain inventory does not match the standard board")
    return CanvasTerrain(pitch, tuple((float(x), float(y)) for x, y in points), resources)


def read_canvas_terrain(screenshot: bytes) -> CanvasTerrain:
    """Locate the base board across viewport sizes and check its terrain inventory."""
    return _read_terrain(_pixels(screenshot))


def _token(rgb, x, y, pitch):
    top, bottom = round(y - 0.132 * pitch), round(y + 0.066 * pitch)
    left, right = round(x - 0.172 * pitch), round(x + 0.172 * pitch)
    # Green intensity isolates both dark and red numerals against the pale disc.
    mask = rgb[top:bottom, left:right, 1] < 147
    rows, cols = np.nonzero(mask)
    if len(rows) < 3 or cols.min() == 0 or cols.max() == mask.shape[1] - 1:
        return None
    glyph = mask[rows.min() : rows.max() + 1, cols.min() : cols.max() + 1]
    ink = (
        np.asarray(
            Image.fromarray(glyph.astype(np.uint8) * 255).resize((6, 8), Image.Resampling.BOX)
        ).flatten()
        / 255
    )
    aspect = glyph.shape[1] / glyph.shape[0]
    distances = np.mean(abs(_INK - ink), axis=1) + 0.32 * abs(_ASPECTS - aspect)
    scores = np.minimum.reduceat(distances, _STARTS)
    first, second = scores.argsort()[:2]
    if scores[first] > 0.24 or scores[second] - scores[first] < 0.03:
        return None
    return int(_NUMBERS[first])


def read_canvas_tiles(screenshot: bytes) -> CanvasTiles:
    """Read a standard board's tiles and reject unresolved number assignments."""
    return _read_tiles(_pixels(screenshot))


def _read_tiles(pixels, known_board=None):
    terrain = _read_terrain(pixels)
    numbers = [
        0 if resource == "DESERT" else _token(pixels, x, y, terrain.pitch)
        for resource, (x, y) in zip(terrain.resources, terrain.token_centers, strict=True)
    ]
    known = Counter(number for number in numbers if number)
    remaining = _TOKENS - known
    if known - _TOKENS or len(remaining) > 1:
        if known_board is not None:
            expected = tuple(tile.number for tile in known_board.tiles)
            if (
                sum(number is None for number in numbers) <= 3
                and terrain.resources == tuple(tile.resource for tile in known_board.tiles)
                and all(
                    number is None or number == saved
                    for number, saved in zip(numbers, expected, strict=True)
                )
            ):
                return CanvasTiles(terrain, expected)
        raise PerceptionError("number tokens could not be verified against the standard inventory")
    if remaining:
        # A token obscured by a piece can be identified only when every unread
        # tile must have the same number according to the visible inventory.
        inferred = next(iter(remaining))
        numbers = [inferred if number is None else number for number in numbers]
    return CanvasTiles(terrain, tuple(numbers))


def read_canvas_board(screenshot: bytes) -> BoardSpec:
    """Read tiles and harbor discounts in the official Classic base theme."""
    pixels = _pixels(screenshot)
    tiles = _read_tiles(pixels)
    return _read_board(pixels, tiles)


def _read_board(pixels, tiles):
    board = tiles.board()
    pitch = tiles.terrain.pitch
    token_points = np.array(tiles.terrain.token_centers)
    center = token_points[BASE_HEXES.index((0, 0))]
    center_offset = np.array((0, -0.32 * pitch))
    vertices = np.array(board.vertices) * (pitch / 2, pitch / (2 * sqrt(3)))
    vertices += center + center_offset
    ports = []
    for endpoints in _HARBOR_EDGES:
        edge = board.edges.index(endpoints)
        tile = next(i for i, edges in enumerate(board.tile_edges) if edge in edges)
        midpoint = vertices[list(endpoints)].mean(axis=0)
        normal = midpoint - token_points[tile] - center_offset
        x, y = midpoint + normal / np.linalg.norm(normal) * (pitch * 0.55, pitch * 0.49)
        resource = _harbor(pixels, x, y, pitch)
        ports.append(Port(endpoints, resource, 3 if resource is None else 2))
    if Counter(port.resource for port in ports) != Counter((*RESOURCES, None, None, None, None)):
        raise PerceptionError("harbor inventory does not match the Classic base layout")
    return replace(board, ports=tuple(ports))


def _harbor(pixels, x, y, pitch):
    def sample(left, top, right, bottom):
        l, r = round(x + left * pitch), round(x + right * pitch)
        t, b = round(y + top * pitch), round(y + bottom * pitch)
        if not (0 <= l < r <= pixels.shape[1] and 0 <= t < b <= pixels.shape[0]):
            raise PerceptionError("harbor marker extends off the screenshot")
        return pixels[t:b, l:r]

    marker = sample(-0.095, -0.14, 0.095, 0.12)
    label = (marker.min(axis=2) > 171) & (np.ptp(marker, axis=2) < 83) & (marker[:, :, 0] > 202)
    badge = np.median(sample(-0.065, -0.16, 0.065, -0.095), axis=(0, 1))
    distances = np.linalg.norm(_HARBOR_RGB - badge, axis=1)
    nearest = distances.argmin()
    if label.mean() < 0.11 or distances[nearest] > 35:
        raise PerceptionError("could not verify a Classic harbor marker")
    return _HARBOR_RESOURCES[nearest]


_PIECE_COLORS = ("red", "blue", "orange", "green")


def _piece_colors(pixels):
    red, green, blue = np.moveaxis(pixels.astype(np.int16), -1, 0)
    return np.stack(
        (
            (red > 125) & (red > green + 85) & (green < 90) & (blue < 100),
            (blue > 140) & (blue > red + 70) & (blue > green + 37),
            (red > 195) & (green >= 119) & (green < 171) & (red > green + 53) & (blue < 110),
            (green > 165) & (green > red + 36) & (green > blue + 63) & (red < 175),
        ),
        axis=-1,
    )


def _piece_samples(colors, points):
    coordinates = np.rint(points).astype(int)
    x, y = np.moveaxis(coordinates, -1, 0)
    if np.any(coordinates < 0) or np.any(coordinates >= colors.shape[:2][::-1]):
        raise PerceptionError("board piece sampling extends off the screenshot")
    return colors[y, x]


def _piece_scores(colors, points):
    return _piece_samples(colors, points).reshape(-1, len(_PIECE_COLORS)).mean(axis=0)


def _buildings(colors, vertices, pitch):
    center = (
        np.array(
            [(x, y) for x in np.linspace(-0.105, 0.105, 11) for y in np.linspace(-0.075, 0.075, 7)]
        )
        * pitch
    )
    roof = np.array(
        [(x, y) for x in np.linspace(-0.10, 0.10, 11) for y in (-0.13, -0.10, -0.07)]
    ) * pitch
    roof_sides = np.array(((-0.085, -0.10), (0.085, -0.10))) * pitch
    wings = np.array([(x, y) for x in (0.16, 0.195, 0.23) for y in (-0.02, 0.02, 0.06)]) * pitch
    base = np.stack(
        np.meshgrid(np.linspace(-0.135, 0.19, 16), (0.05, 0.065, 0.08, 0.095)), axis=-1
    ) * pitch
    for vertex, point in enumerate(vertices):
        anchors = point + pitch * np.array(((0, 0), (0, -0.08), (0, 0.08)))
        scores = np.stack([_piece_scores(colors, anchor + center) for anchor in anchors])
        anchor = 0
        owner = scores[0].argmax()
        # Meeting roads can color over half of the central patch without a building.
        # A visible production glow can cover the center while leaving the roof clear.
        roof_visible = (
            scores[0, owner] >= 0.38
            and _piece_scores(colors, point + roof)[owner] >= 0.72
            and _piece_samples(colors, point + roof_sides)[:, owner].all()
        )
        if scores[0, owner] <= 0.60 and not roof_visible:
            anchor, owner = np.unravel_index(scores.argmax(), scores.shape)
            if scores[0, owner] < 0.32 or scores[anchor, owner] < 0.70:
                continue
        if _piece_scores(colors, anchors[anchor] + roof)[owner] < 0.26:
            continue
        left = _piece_scores(colors, anchors[anchor] + wings * (-1, 1))[owner]
        right = _piece_scores(colors, anchors[anchor] + wings)[owner]
        wide_rows = _piece_samples(colors, point + base)[..., owner].sum(axis=1) >= 15
        side_coverage = min(left, right)
        level = 2 if side_coverage >= 0.38 or (side_coverage >= 0.22 and wide_rows.sum() >= 2) else 1
        yield vertex, _PIECE_COLORS[owner], level


def _roads(board, colors, vertices, pitch, robber_anchor=None):
    for edge, endpoints in enumerate(board.edges):
        start, end = vertices[list(endpoints)]
        line = np.linspace(start, end, 11)[2:-2]
        dx, dy = end - start
        unit = np.array((dy, -dx)) / np.hypot(dx, dy)
        band = line[:, None, :] + unit * np.linspace(-0.032, 0.032, 5)[:, None] * pitch
        offsets = np.array([(0, offset * pitch) for offset in (0, -0.055, 0.055, -0.10, 0.10)])
        cross_sections = _piece_samples(
            colors, band[None] + offsets[:, None, None, :]
        ).mean(axis=2)
        middle = cross_sections[:, 1:-1]
        matches = (middle.mean(axis=1) > 0.55) & ((middle >= 0.4).sum(axis=1) >= 4)
        if robber_anchor is not None and np.linalg.norm(line[3] - robber_anchor) < 0.58 * pitch:
            # The red robber can color the middle of a nearby edge. Require a
            # red road there to have visible color at both ends of the band.
            matches[:, 0] &= (cross_sections[:, 0, 0] >= 0.4) & (cross_sections[:, -1, 0] >= 0.4)
        candidates = np.flatnonzero(matches.any(axis=0))
        if len(candidates) > 1:
            raise PerceptionError("multiple piece colors overlap one road")
        if len(candidates) == 1:
            yield edge, _PIECE_COLORS[candidates[0]]


def read_canvas_position(
    screenshot: bytes, *, known_board: BoardSpec | None = None
) -> CanvasPosition:
    """Read Classic board geometry, harbors, and visible standard-color pieces."""
    pixels = _pixels(screenshot)
    tiles = _read_tiles(pixels, known_board)
    if known_board is None:
        board = _read_board(pixels, tiles)
    else:
        if tiles.board().tiles != known_board.tiles:
            raise PerceptionError("live terrain or number tokens differ from the verified board")
        board = known_board
    pitch = tiles.terrain.pitch
    origin = np.array(tiles.terrain.token_centers[BASE_HEXES.index((0, 0))]) + (0, -0.24 * pitch)
    vertices = origin + np.array(board.vertices) * (pitch / 2, pitch / (2 * sqrt(3)))
    edges = vertices[np.array(board.edges)].mean(axis=1)
    colors = _piece_colors(pixels)
    robber, targets = _robber(pixels, tiles.terrain)
    robber_anchor = None
    if robber is not None:
        robber_anchor = np.array(tiles.terrain.token_centers[robber]) - np.array((0.29, 0.25)) * pitch
    return CanvasPosition(
        board,
        tuple(map(tuple, vertices.tolist())),
        tuple(map(tuple, edges.tolist())),
        tuple(_buildings(colors, vertices, pitch)),
        tuple(_roads(board, colors, vertices, pitch, robber_anchor)),
        robber,
        targets,
    )


def _robber(pixels, terrain):
    pitch = terrain.pitch
    targets = tuple((x, y - 0.38 * pitch) for x, y in terrain.token_centers)
    return locate_canvas_robber(pixels, targets, pitch), targets


def locate_canvas_robber(pixels, targets, pitch):
    """Read the robber marker against the already verified board coordinates."""
    dx, dy = np.meshgrid(
        np.linspace(-0.053, 0.053, 7) * pitch, np.linspace(-0.19, 0.19, 23) * pitch
    )
    found = []
    raised = []
    for tile, (x, target_y) in enumerate(targets):
        y = target_y + 0.38 * pitch
        cols = np.rint(x - pitch * 0.29 + dx).astype(int)
        if cols.min() < 0 or cols.max() >= pixels.shape[1]:
            continue
        # The live viewport can draw the robber higher relative to the number.
        score = 0.0
        for offset in (0.25, 0.35, 0.52):
            rows = np.rint(y - pitch * offset + dy).astype(int)
            if rows.min() < 0 or rows.max() >= pixels.shape[0]:
                continue
            sample = pixels[rows, cols].astype(int)
            red, green, blue = np.moveaxis(sample, -1, 0)
            crimson = (red > 115) & (red > green + 47) & (red > blue + 38) & (green < 105)
            pale = (red > 139) & (green > 120) & (blue > 115) & (np.ptp(sample, axis=2) < 80)
            if crimson[:6].mean() > 0.30:
                confidence = crimson.mean() * pale.mean()
                if offset == 0.52:
                    raised.append((confidence, tile))
                else:
                    score = max(score, confidence)
        if score > 0.075:
            found.append((score, tile))
    if raised:
        # The robber rises while destination buttons are displayed. Require
        # strong separation from every other tile before using its raised pose.
        confidence, tile = max(raised)
        other = max((n for n, candidate in (*found, *raised) if candidate != tile), default=0)
        if confidence >= 0.16 and confidence - other >= 0.055:
            return tile
    found.sort(reverse=True)
    if len(found) == 1 or (
        len(found) > 1 and found[0][0] >= 0.16 and found[0][0] - found[1][0] >= 0.055
    ):
        return found[0][1]
    return None
