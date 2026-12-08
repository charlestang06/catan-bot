"""A learned four-player opening policy with a public tile-to-settlement encoder."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .contracts import RESOURCES, Observation
from .planner.opening_position_value import FEATURE_NAMES, opening_slate, setup_stage

MODEL_TYPE = "settlement-graph-v1"
_METRICS = len(FEATURE_NAMES) + 7
_TILE_DIM = len(RESOURCES) + 2
_HEX_FEATURES = np.zeros((1 + len(RESOURCES) * 13, _TILE_DIM), dtype=np.float32)
for _resource in range(len(RESOURCES)):
    for _number in (2, 3, 4, 5, 6, 8, 9, 10, 11, 12):
        _row = _HEX_FEATURES[1 + 13 * _resource + _number]
        _row[_resource] = 1
        _row[-2:] = (_number / 12, (6 - abs(7 - _number)) / 5)


@dataclass
class OpeningMenu:
    metrics: np.ndarray
    tiles: np.ndarray
    pips: np.ndarray


def opening_menu(view: Observation) -> OpeningMenu:
    """Keep the engine's full legal menu order; every feature uses the mover's view."""
    stage = setup_stage(view)
    if stage is None:
        raise ValueError("opening policy requires a standard settlement placement")
    # The neutral first action only anchors opening_slate's ordering. Every site
    # is included and mapped back to legal order, independently of any teacher.
    options = {
        o.action: o for o in opening_slate(view, view.legal_actions[0], include_remaining=True)
    }
    ordered = [options[action] for action in view.legal_actions]
    base = np.asarray([o.features for o in ordered], dtype=np.float32)
    recipe = np.asarray([o.recipe_score for o in ordered], dtype=np.float32)
    production = base[:, FEATURE_NAMES.index("site_pips")]
    frontier = base[:, FEATURE_NAMES.index("frontier_pips")]
    ports = base[:, FEATURE_NAMES.index("port_production")]
    frontier_sites = base[:, FEATURE_NAMES.index("frontier_sites")]
    frontier_value = frontier + 2.5 * ports + 0.4 * frontier_sites
    stage_number = np.full(len(ordered), stage - 1, dtype=np.float32)
    metrics = np.column_stack(
        (
            base,
            recipe,
            production - production.max(),
            recipe - recipe.max(),
            frontier_value - frontier_value.max(),
            stage_number,
            np.full_like(stage_number, view.player_id / 3),
            np.full_like(stage_number, len(ordered) / 54),
        )
    ).astype(np.float32)

    # Each settlement has at most three producing neighbors. Rows 0:3 are the
    # candidate and 3:6 are the observer's existing settlement, if any. A hex
    # adjacent to both contributes twice, as it does during real production.
    board = view.board
    neighbors = [[] for _ in board.vertices]
    for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
        if not tile.number or tile.resource not in RESOURCES:
            continue
        tile_type = 1 + 13 * RESOURCES.index(tile.resource) + tile.number
        for vertex in vertices:
            neighbors[vertex].append(tile_type)
    tiles = np.zeros((len(ordered), 6), dtype=np.int64)
    for i, action in enumerate(view.legal_actions):
        for j, vec in enumerate(neighbors[action.target]):
            tiles[i, j] = vec
    for building in view.buildings:
        if building.owner == view.player_id:
            for j, vec in enumerate(neighbors[building.vertex], start=3):
                tiles[:, j] = vec
    # Exact expected gross cards by resource over 36 rolls, before blocking
    # or bank limits. The self-supervised head only gets the tile embeddings.
    incident = _HEX_FEATURES[tiles]
    pips = (incident[:, :, : len(RESOURCES)] * (incident[:, :, -1:] * 5)).sum(axis=1)
    return OpeningMenu(metrics, tiles, pips)


@dataclass
class OpeningOutput:
    logits: torch.Tensor
    production_pips: torch.Tensor
    memory: None = None


class SettlementGraphPolicy(nn.Module):
    """Score each legal settlement from incident hexes and public candidate features."""

    def __init__(self, width: int = 32):
        super().__init__()
        if type(width) is not int or width < 1:
            raise ValueError("width must be a positive integer")
        self.width = width
        self.register_buffer("metric_mean", torch.zeros(_METRICS))
        self.register_buffer("metric_scale", torch.ones(_METRICS))
        self.register_buffer("hex_features", torch.from_numpy(_HEX_FEATURES.copy()))
        self.tile_encoder = nn.Sequential(
            nn.Linear(_TILE_DIM, width), nn.SiLU(), nn.Linear(width, width)
        )
        self.production = nn.Linear(width, len(RESOURCES), bias=False)
        self.actor = nn.Sequential(
            nn.Linear(_METRICS + 2 * width, width), nn.SiLU(), nn.Linear(width, 1)
        )

    def score(self, metrics, tiles):
        # Encode the finite set of terrain/number types once per batch.
        encoded = self.tile_encoder(self.hex_features)[tiles] * tiles.ne(0).unsqueeze(-1)
        candidate = encoded[..., :3, :].sum(-2)
        previous = encoded[..., 3:, :].sum(-2)
        values = (metrics - self.metric_mean) / self.metric_scale
        logits = self.actor(torch.cat((values, candidate, previous), dim=-1)).squeeze(-1)
        return OpeningOutput(logits, self.production(candidate + previous))

    def forward(self, view: Observation, memory=None):
        if memory is not None:
            raise ValueError("the observed opening board fully specifies earlier placements")
        menu = opening_menu(view)
        device = self.metric_mean.device
        return self.score(
            torch.as_tensor(menu.metrics, device=device),
            torch.as_tensor(menu.tiles, device=device),
        )

    @torch.no_grad()
    def act(self, view: Observation, memory=None, *, deterministic=True):
        out = self(view, memory)
        choice = (
            out.logits.argmax()
            if deterministic
            else torch.distributions.Categorical(logits=out.logits).sample()
        )
        return view.legal_actions[int(choice)], out.memory


def weight_digest(model: nn.Module) -> str:
    digest = hashlib.sha256()
    for name, tensor in model.state_dict().items():
        digest.update(name.encode())
        digest.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    return digest.hexdigest()


def load_opening_policy(path: str | Path, *, expected_weights_sha256: str):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint["model_type"] != MODEL_TYPE:
        raise ValueError("unexpected opening checkpoint type")
    model = SettlementGraphPolicy(checkpoint["width"])
    model.load_state_dict(checkpoint["model_state"])
    if weight_digest(model) != expected_weights_sha256:
        raise ValueError("opening checkpoint weights differ from the frozen training report")
    return model.eval()
