"""Trainable ordinary policy over one pretrained evaluation and the acting seat's legal menu."""

from functools import lru_cache

import numpy as np
import torch
from torch import nn

RES = ("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE")
KINDS = (
    "ROLL",
    "END_TURN",
    "BUILD_SETTLEMENT",
    "BUILD_CITY",
    "BUILD_ROAD",
    "BUY_DEVELOPMENT_CARD",
    "MARITIME_TRADE",
    "MOVE_ROBBER",
    "PLAY_KNIGHT_CARD",
    "PLAY_ROAD_BUILDING",
    "PLAY_MONOPOLY",
    "PLAY_YEAR_OF_PLENTY",
)
PHASES = ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD", "PLAY_TURN", "MOVE_ROBBER")
PROTECTED = {"TRADE_RESPONSE", "DISCARD"}


@lru_cache(maxsize=32)
def topology(board):
    sites = np.zeros((len(board.vertices), 22), dtype=np.float32)
    tiles = np.zeros((len(board.tiles), 22), dtype=np.float32)
    for t in board.tiles:
        if t.resource in RES:
            tiles[t.id, RES.index(t.resource)] = (6 - abs(7 - t.number)) / 6
            tiles[t.id, 5 + t.number - 2] = 1
        sites[list(board.tile_vertices[t.id])] += tiles[t.id]
    for p in board.ports:
        sites[list(p.vertices), 16 + (0 if p.resource is None else 1 + RES.index(p.resource))] = (
            1 / p.ratio
        )
    return sites, tiles


def role(view):
    if view.context.kind == PHASES[0]:
        return 0
    if view.context.kind == PHASES[1]:
        return 1
    if view.context.kind == "PLAY_TURN" and view.context.has_rolled and not view.context.free_roads:
        return 2
    return 3


def features(view, scores, queries, wins):
    if view.player_id != view.context.actor or view.context.kind in PROTECTED:
        raise ValueError("Expected an ordinary choice for the acting seat")
    n = len(view.legal_actions)
    scores = np.asarray(scores, np.float32)
    q = np.asarray(queries, np.float32)
    wins = np.asarray(wins, np.float32)
    if scores.shape != (n,) or q.shape != (1216,) or wins.shape != (4,):
        raise ValueError("Unexpected pretrained output shape")
    sites, tiles = topology(view.board)
    owners = np.zeros((len(sites), 4), dtype=np.float32)
    for b in view.buildings:
        owners[b.vertex, (b.owner - view.player_id) % 4] = b.level / 2
    players = sorted(view.players, key=lambda p: (p.player_id - view.player_id) % 4)
    rel_players = [
        v
        for p in players
        for v in (
            p.victory_points / 10,
            p.resource_count / 15,
            p.development_count / 8,
            p.longest_road / 15,
            p.played_knights / 8,
            p.settlements_left / 5,
            p.cities_left / 4,
            p.roads_left / 15,
        )
    ]
    context = [
        *np.eye(4, dtype=np.float32)[role(view)],
        view.context.turn_number / 100,
        view.context.has_rolled,
        view.context.free_roads / 2,
        *np.asarray(view.hand) / 8,
        *np.asarray(view.development) / 5,
        *rel_players,
    ]
    state = np.r_[q / max(0.001, np.sqrt(np.mean(q * q))), wins, context].astype(np.float32)
    terms = []
    high = float(scores.max())
    spread = max(0.01, float(scores.std()))
    for i, move in enumerate(view.legal_actions):
        if move.kind not in KINDS:
            raise ValueError(f"Unexpected native ordinary kind {move.kind}")
        terms0 = np.zeros(22 + 4, dtype=np.float32)
        if move.kind in ("BUILD_SETTLEMENT", "BUILD_CITY"):
            terms0 = np.r_[sites[move.target], owners[move.target]]
        elif move.kind == "BUILD_ROAD":
            ends = list(view.board.edges[move.target])
            terms0 = np.r_[sites[ends].mean(axis=0), owners[ends].mean(axis=0)]
        elif move.kind == "MOVE_ROBBER":
            vertices = list(view.board.tile_vertices[move.target])
            terms0 = np.r_[tiles[move.target], owners[vertices].sum(axis=0)]
        gap = scores[i] - high
        terms.append(
            [
                *(move.kind == k for k in KINDS),
                *terms0,
                *(move.resource == r for r in RES),
                *(move.second_resource == r for r in RES),
                *np.asarray(move.give) / 4,
                *np.asarray(move.receive) / 4,
                *(
                    move.partner is not None and (move.partner - view.player_id) % 4 == s
                    for s in range(4)
                ),
                np.clip(gap, -15, 0) / 5,
                np.clip(gap / spread, -8, 0) / 4,
            ]
        )
    return state, np.asarray(terms, np.float32)


class OpeningResidual(nn.Module):
    def __init__(self, state_dim, term_dim):
        super().__init__()
        self.state = nn.Sequential(
            nn.Linear(state_dim, 64), nn.LayerNorm(64), nn.SiLU(), nn.Linear(64, 48)
        )
        self.option = nn.Sequential(nn.Linear(term_dim, 64), nn.SiLU(), nn.Linear(64, 48))
        self.readout = nn.Sequential(nn.SiLU(), nn.Linear(48, 32), nn.SiLU(), nn.Linear(32, 1))

    def forward(self, state, options, prior):
        h = self.state(state)[:, None] + self.option(options)
        correction = 2.5 * torch.tanh(self.readout(h).squeeze(-1) / 2.5)
        return prior + correction
