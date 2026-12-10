"""Read the visible Classic board from its attached Chrome renderer."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from math import dist, sqrt

from ...board import BoardSpec, Port
from ...contracts import RESOURCES
from ..errors import PerceptionPending
from .canvas_board import BASE_HEXES, CanvasPosition

# The public Pixi bundle provides the renderer class. Observe only objects
# presented to the visible game canvas, never stores or network messages.
INSTALL_RENDER_OBSERVER = """
    () => {
        const key = Symbol.for('catan-bot.visible-colonist-renderer');
        if (window[key]) return true;
        const chunks = window.webpackChunkkatan;
        if (!Array.isArray(chunks)) return false;
        let Renderer;
        chunks.push([[Symbol('catan-bot-visible-renderer')], {}, require => {
            Renderer = require(39304)?.PIXI?.Renderer;
        }]);
        const prototype = Renderer?.prototype;
        const original = prototype?.render;
        if (typeof original !== 'function') return false;
        const state = {renderer: null, stage: null};
        function observe(stage, options) {
            const result = original.call(this, stage, options);
            if (this.view === document.getElementById('game-canvas') && !options?.renderTexture) {
                state.renderer = this;
                state.stage = stage;
            }
            return result;
        }
        state.detach = () => {
            if (prototype.render === observe) prototype.render = original;
            delete window[key];
        };
        prototype.render = observe;
        window[key] = state;
        return true;
    }
"""

READ_RENDER_SCENE = """
    () => {
        const state = window[Symbol.for('catan-bot.visible-colonist-renderer')];
        const canvas = document.getElementById('game-canvas');
        if (!canvas || state?.renderer?.view !== canvas || !state.stage) return null;
        const rect = canvas.getBoundingClientRect();
        const screen = state.renderer.screen;
        if (!screen.width || !screen.height || !rect.width || !rect.height) return null;
        const sx = rect.width / screen.width;
        const sy = rect.height / screen.height;
        const point = (x, y) => [rect.left + x * sx, rect.top + y * sy];
        const sprites = [];
        const walk = (node, path) => {
            if (!node.visible || !node.renderable || node.worldAlpha <= 0) return;
            const name = node.texture?.textureCacheIds?.[0];
            if (typeof name === 'string') {
                const world = node.worldTransform;
                const bounds = node.getBounds(true);
                sprites.push({
                    path, name, point: point(world.tx, world.ty),
                    bounds: [...point(bounds.x, bounds.y), bounds.width * sx, bounds.height * sy],
                    alpha: node.worldAlpha, interactive: node.eventMode === 'static' || node.eventMode === 'dynamic',
                });
            }
            for (const [index, child] of (node.children || []).entries()) walk(child, [...path, index]);
        };
        walk(state.stage, []);
        return sprites;
    }
"""

DETACH_RENDER_OBSERVER = """
    () => window[Symbol.for('catan-bot.visible-colonist-renderer')]?.detach()
"""

_RESOURCES = dict(zip(("lumber", "brick", "wool", "grain", "ore"), RESOURCES, strict=True))
_TERRAIN = {**_RESOURCES, "desert": "DESERT"}
_PIECE = re.compile(r"(settlement|city|road)_(red|blue|orange|green|black)")
_TOKEN = re.compile(r"prob_([2-68-9]|1[012])")


def _nearest(point, candidates, limit):
    distances = sorted((dist(point, other), i) for i, other in enumerate(candidates))
    if distances[0][0] > limit or (len(distances) > 1 and distances[1][0] == distances[0][0]):
        raise PerceptionPending("a rendered object does not match the verified board geometry")
    return distances[0][1]


def _center(sprite):
    x, y, width, height = sprite["bounds"]
    return x + width / 2, y + height / 2


def read_attached_position(scene):
    """Decode asset labels and their coordinates into the shared board representation."""
    terrain = {}
    numbers = {}
    for item in scene:
        name, path = item["name"], tuple(item["path"])
        match = re.fullmatch(r"tile_(lumber|brick|wool|grain|ore|desert)_empty", name)
        token = _TOKEN.fullmatch(name)
        if match:
            terrain[path[:-1]] = (_TERRAIN[match[1]], item["bounds"])
        elif token:
            numbers[path[:-2]] = int(token[1])
    if (
        len(terrain) != 19
        or Counter(resource for resource, _ in terrain.values())
        != Counter(dict(zip((*RESOURCES, "DESERT"), (4, 3, 4, 4, 3, 1), strict=True)))
        or Counter(numbers.values()) != Counter((2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12))
        or set(numbers) != {key for key, (resource, _) in terrain.items() if resource != "DESERT"}
    ):
        raise PerceptionPending("the rendered Classic tiles and number tokens have not settled")
    roots = {path[:-1] for path in terrain}
    if len(roots) != 1:
        raise PerceptionPending("the rendered tiles do not share one board")
    (root,) = roots

    ordered = sorted(terrain, key=lambda key: (round(terrain[key][1][1]), terrain[key][1][0]))
    locations = tuple(tuple(terrain[key][1][:2]) for key in ordered)
    pitch = (locations[2][0] - locations[0][0]) / 2
    if pitch <= 0:
        raise PerceptionPending("the rendered board has no verified scale")
    center_x, center_y = locations[9]
    for (x, y), (q, r) in zip(locations, BASE_HEXES, strict=True):
        if dist((x, y), (center_x + (q + r / 2) * pitch, center_y + r * pitch * sqrt(3) / 2)) > 0.04 * pitch:
            raise PerceptionPending("the rendered tiles do not form the Classic board lattice")
    origin = center_x + 0.508 * pitch, center_y + (1 / sqrt(3) + 0.009) * pitch
    board = BoardSpec.from_hexes(
        BASE_HEXES, (terrain[key][0] for key in ordered), (numbers.get(key, 0) for key in ordered)
    )
    vertices = tuple((origin[0] + x * pitch / 2, origin[1] + y * pitch / (2 * sqrt(3))) for x, y in board.vertices)
    edges = tuple(
        ((vertices[a][0] + vertices[b][0]) / 2, (vertices[a][1] + vertices[b][1]) / 2)
        for a, b in board.edges
    )
    centers = tuple(
        (origin[0] + (q + r / 2) * pitch, origin[1] + r * pitch * sqrt(3) / 2)
        for q, r in BASE_HEXES
    )
    targets = tuple((x, y - pitch / (3 * sqrt(3))) for x, y in centers)

    paths = {tuple(item["path"]): item for item in scene}
    ports = []
    buildings = []
    roads = []
    robbers = []
    for item in scene:
        name = item["name"]
        path = tuple(item["path"])
        if path[:-1] != root:
            continue
        piece = _PIECE.fullmatch(name)
        if name == "port" or name.removeprefix("port_") in _RESOURCES and name.startswith("port_"):
            path = tuple(item["path"])
            piers = [paths.get((*path[:-1], path[-1] - offset)) for offset in (2, 1)]
            if any(pier is None or pier["name"] != "port_pier" for pier in piers):
                raise PerceptionPending("the rendered harbor has no verified pair of piers")
            ends = tuple(sorted(_nearest(pier["point"], vertices, 0.24 * pitch) for pier in piers))
            if ends not in board.edges:
                raise PerceptionPending("harbor piers do not match a board edge")
            resource = _RESOURCES.get(name.removeprefix("port_"))
            ports.append(Port(ends, resource, 2 if resource else 3))
        elif piece and item["alpha"] > 0.89:
            kind, color = piece.groups()
            if kind == "road":
                roads.append((_nearest(item["point"], edges, 0.04 * pitch), color))
            else:
                x, y = item["point"]
                x += item["bounds"][2] / 2
                y += pitch / (2 * sqrt(3))
                buildings.append((_nearest((x, y), vertices, 0.09 * pitch), color, 2 if kind == "city" else 1))
        elif name in ("icon_robber", "icon_robber_santa"):
            x, y = _center(item)
            robbers.append(_nearest((x + 0.29 * pitch, y + 0.16 * pitch), centers, 0.52 * pitch))
    if (
        Counter(port.resource for port in ports) != Counter((*RESOURCES, None, None, None, None))
        or len({port.vertices for port in ports}) != 9
        or len({piece[0] for piece in buildings}) != len(buildings)
        or len({piece[0] for piece in roads}) != len(roads)
        or len(set(robbers)) != 1
    ):
        raise PerceptionPending("the rendered harbors, pieces, or robber have not settled")
    board = replace(board, ports=tuple(sorted(ports, key=lambda port: port.vertices)))
    return CanvasPosition(board, vertices, edges, tuple(sorted(buildings)), tuple(sorted(roads)), robbers[0], targets)


def read_attached_confirmation(scene, points, pitch):
    """Bind a visible confirmation to its selected destination marker."""
    rings = {
        tuple(round(n, 1) for n in _center(sprite))
        for sprite in scene if sprite["name"] == "icon_highlight_circle_white"
    }
    controls = {
        tuple(round(n, 1) for n in _center(sprite))
        for sprite in scene if sprite["name"] == "bg_button"
    }
    matches = {
        (action, confirm)
        for action, point in points.items()
        for ring_x, ring_y in rings
        if dist(point, (ring_x, ring_y)) < 0.14 * pitch
        for confirm in controls
        if abs(ring_x - confirm[0]) < 0.12 * pitch
        and 0.40 < (ring_y - confirm[1]) / pitch < 0.67
    }
    return next(iter(matches)) if len(matches) == 1 else None
