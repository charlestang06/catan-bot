"""End-to-end four-seat Catan policy and winner model from an individual player's view."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from ..board import BoardSpec
from ..contracts import RESOURCES, Observation
from ..policy import PHASES
from ..seat_graph import _ACTION_DIM, _KINDS, _bounds, _menu_inputs
from .afterstates import AfterstateEncoder

_HISTORY = (
    "BUILD_ROAD",
    "BUILD_SETTLEMENT",
    "BUILD_CITY",
    "BUY_DEVELOPMENT_CARD",
    "PLAY_KNIGHT_CARD",
    "DOMESTIC_TRADE",
    "REJECT_TRADE",
    "MARITIME_TRADE",
    "DISCARD",
    "STEAL",
)
# Spatial inputs: node kind, desert, resource, production, port type, number tokens.
_SPATIAL = 3 + 1 + 5 + 5 + 6 + 11
_YIELD = slice(9, 14)
_SEAT = 11 + 5 + 5 + 12 + 5 + len(_HISTORY) + 5
_CONTEXT = len(PHASES) + 7 + 5 + 5 + 1 + 4 + 10


@dataclass(frozen=True, eq=False)
class _Board:
    features: torch.Tensor
    neighbors: torch.Tensor
    inverse_degree: torch.Tensor
    vertex_offset: int
    edge_offset: int
    production: np.ndarray


@lru_cache(maxsize=64)
def _board(board: BoardSpec) -> _Board:
    """Keep only public topological constants here. All occupancies belong to one observation."""
    vertex_offset = len(board.tiles)
    edge_offset = vertex_offset + len(board.vertices)
    count = edge_offset + len(board.edges)
    features = np.zeros((count, _SPATIAL), dtype=np.float32)
    neighbors = [[] for _ in range(count)]

    def link(a, b):
        neighbors[a].append(b)
        neighbors[b].append(a)

    for tile in board.tiles:
        row = features[tile.id]
        row[0] = 1
        if tile.resource in RESOURCES:
            resource = RESOURCES.index(tile.resource)
            row[4 + resource] = 1
            # Probability in units of six outcomes of the 36-way dice distribution.
            row[_YIELD][resource] = (6 - abs(7 - tile.number)) / 6 if tile.number else 0
            if tile.number:
                row[20 + tile.number - 2] = 1
        else:
            row[3] = 1
        for vertex in board.tile_vertices[tile.id]:
            node = vertex_offset + vertex
            link(tile.id, node)
            features[node, _YIELD] += row[_YIELD]
            features[node, 20:] += row[20:]
    features[vertex_offset:edge_offset, 1] = 1
    for port in board.ports:
        for vertex in port.vertices:
            kind = 0 if port.resource is None else 1 + RESOURCES.index(port.resource)
            features[vertex_offset + vertex, 14 + kind] = 1 / port.ratio
    for edge, (a, b) in enumerate(board.edges):
        node = edge_offset + edge
        features[node, 2] = 1
        link(node, vertex_offset + a)
        link(node, vertex_offset + b)
    indices = np.full((count, 6), -1, dtype=np.int64)
    for i, adjacent in enumerate(neighbors):
        indices[i, : len(adjacent)] = adjacent
    degrees = np.asarray([1 / max(1, len(row)) for row in neighbors], dtype=np.float32)
    return _Board(
        torch.from_numpy(features),
        torch.from_numpy(indices),
        torch.from_numpy(degrees[:, None]),
        vertex_offset,
        edge_offset,
        features[:, _YIELD],
    )


@dataclass(frozen=True, eq=False)
class EncodedDecision:
    """CPU replay input. Decisions on the same board share its immutable spatial features."""

    board: _Board
    owner: torch.Tensor  # clockwise relative seat, or 4 for unoccupied
    level: torch.Tensor  # 1 for road/settlement, 2 for city
    robber_tile: int
    seats: torch.Tensor
    context: torch.Tensor
    actions: torch.Tensor
    locations: torch.Tensor  # -1 when a candidate has no spatial target
    partners: torch.Tensor  # 4 when a candidate has no counterparty


@dataclass(frozen=True)
class GraphOutput:
    logits: torch.Tensor
    win_logits: torch.Tensor
    state: torch.Tensor
    options: torch.Tensor
    seat_state: torch.Tensor


def _history(view):
    """Count distinct visible decisions and recent resource flows to each relative seat."""
    result = np.zeros((4, len(_HISTORY) + 5), dtype=np.float32)
    counted = set()
    for event in view.events[-32:]:
        key = (event.sequence, event.kind, event.actor)
        if event.actor is not None and event.kind in _HISTORY and key not in counted:
            counted.add(key)
            result[(event.actor - view.player_id) % 4, _HISTORY.index(event.kind)] += 0.125
        if event.recipient is not None:
            recipient = (event.recipient - view.player_id) % 4
            for index, (give, receive) in enumerate(zip(event.give, event.receive, strict=True)):
                result[recipient, len(_HISTORY) + index] += (receive - give) / 10
        if (
            event.kind in ("STEAL", "DISCARD")
            and event.actor is not None
            and event.resource in RESOURCES
        ):
            column = len(_HISTORY) + RESOURCES.index(event.resource)
            actor = (event.actor - view.player_id) % 4
            if event.kind == "STEAL":
                result[actor, column] += event.count / 10
                if event.recipient is not None:
                    result[(event.recipient - view.player_id) % 4, column] -= event.count / 10
            else:
                result[actor, column] -= event.count / 10
    return result


def _context(view):
    ctx = view.context
    phase = [float(ctx.kind == phase) for phase in PHASES]
    partner = None
    give, receive = (0,) * 5, (0,) * 5
    if ctx.offer is not None and view.player_id in (ctx.offer.proposer, ctx.offer.recipient):
        give, receive = ctx.offer.for_player(view.player_id)
        other = ctx.offer.proposer if view.player_id == ctx.offer.recipient else ctx.offer.recipient
        partner = (other - view.player_id) % 4
    return torch.tensor(
        [
            *phase,
            ctx.has_rolled,
            ctx.has_played_development_card,
            ctx.discard_remaining / 10,
            ctx.free_roads / 2,
            ctx.turn_number / 100,
            view.rules.victory_points / 10,
            view.rules.robber_discard_threshold / 7,
            *(x / 5 for x in view.development),
            *(x / 20 for x in (view.bank or (0,) * 5)),
            float(view.bank is not None),
            *(float(partner == i) for i in range(4)),
            *(x / 4 for x in give + receive),
        ],
        dtype=torch.float32,
        device="cpu",
    )


class BoardGraph(nn.Module):
    """The 48-wide, two-message-layer board encoder of the released policy."""

    def __init__(self):
        super().__init__()
        h = 48
        self.node_in = nn.Linear(_SPATIAL + 6, h)
        self.updates = nn.ModuleList(nn.Linear(2 * h, h) for _ in range(2))
        self.norms = nn.ModuleList(nn.LayerNorm(h) for _ in self.updates)
        self.seat_in = nn.Linear(_SEAT + h, h)
        self.state_in = nn.Linear(_CONTEXT + 5 * h, h)
        self.action_in = nn.Sequential(nn.Linear(_ACTION_DIM + 3 * h, h), nn.SiLU())
        self.policy_score = nn.Linear(h, 1)
        self.family = nn.Linear(h, len(_KINDS))
        self.value = nn.Sequential(nn.Linear(2 * h, h), nn.SiLU(), nn.Linear(h, 1))
        # Relative seat identity is useful even when their current public holdings match.
        self.seat_position = nn.Embedding(4, h)
        self.afterstate_encoder = AfterstateEncoder(h)

    @staticmethod
    @torch.inference_mode(False)
    @torch.no_grad()
    def encode(view: Observation) -> EncodedDecision:
        if view.rules.player_count != 4 or sorted(p.player_id for p in view.players) != list(
            range(4)
        ):
            raise ValueError("end-to-end policy requires four seats with IDs 0 through 3")
        if view.player_id not in range(4):
            raise ValueError("observer must be seated at the table")
        board = _board(view.board)
        spatial_count = board.features.shape[0]
        owner = np.full(spatial_count, 4, dtype=np.int8)
        level = np.zeros(spatial_count, dtype=np.float32)
        production = np.zeros((4, 5), dtype=np.float32)
        blocked_vertices = (
            set(view.board.tile_vertices[view.robber_tile]) if view.robber_tile >= 0 else set()
        )
        for building in view.buildings:
            seat = (building.owner - view.player_id) % 4
            node = board.vertex_offset + building.vertex
            owner[node], level[node] = seat, building.level
            production[seat] += board.production[node] * building.level
            if building.vertex in blocked_vertices:
                production[seat] -= board.production[view.robber_tile] * building.level
        for road in view.roads:
            node = board.edge_offset + road.edge
            owner[node], level[node] = (road.owner - view.player_id) % 4, 1
        order = tuple((view.player_id + i) % 4 for i in range(4))
        players = {p.player_id: p for p in view.players}
        beliefs = {b.player_id: b for b in view.beliefs}
        bounds = _bounds(view, order)
        history = _history(view)
        seats = []
        for i, seat in enumerate(order):
            p = players[seat]
            belief = beliefs.get(seat)
            hand = view.hand if i == 0 else (belief.expected if belief else (0,) * 5)
            variance = belief.variance if i and belief else (0,) * 5
            seats.append(
                [
                    p.victory_points / view.rules.victory_points,
                    p.resource_count / 20,
                    p.development_count / 10,
                    p.roads_left / 15,
                    p.settlements_left / 5,
                    p.cities_left / 4,
                    p.longest_road / 15,
                    p.played_knights / 3,
                    p.has_longest_road,
                    p.has_largest_army,
                    seat == view.context.turn_owner,
                    *(x / 10 for x in hand),
                    *(x / 100 for x in variance),
                    *bounds[i],
                    *production[i],
                    *history[i],
                ]
            )
        # Shared schema covers trade prices, partner, resource picks and the spatial target.
        rows, locations, partners = _menu_inputs(
            view,
            (board.vertex_offset, board.edge_offset, players),
            (),
        )
        return EncodedDecision(
            board,
            torch.from_numpy(owner),
            torch.from_numpy(level),
            view.robber_tile,
            torch.tensor(seats, dtype=torch.float32, device="cpu"),
            _context(view),
            torch.tensor(rows, dtype=torch.float32, device="cpu").reshape(-1, _ACTION_DIM),
            torch.tensor(
                [v if v != spatial_count else -1 for v in locations], dtype=torch.long, device="cpu"
            ),
            torch.tensor(partners, dtype=torch.long, device="cpu"),
        )

    def forward(self, view: Observation) -> GraphOutput:
        """Encode one native legal menu. The trailing node is the public padding sentinel."""
        x = self.encode(view)
        static = x.board.features.unsqueeze(0)
        neighbors = x.board.neighbors.unsqueeze(0)
        flat_neighbors = x.board.neighbors.flatten().remainder(len(x.board.neighbors) + 1)
        inverse = x.board.inverse_degree.unsqueeze(0)
        owner = x.owner.unsqueeze(0)
        level = x.level.unsqueeze(0)
        seat_ids = torch.arange(4)
        occupancy = (owner.unsqueeze(-1) == seat_ids).to(static.dtype)
        blocked = (torch.arange(static.shape[1]) == x.robber_tile).to(static.dtype).unsqueeze(0)
        nodes = F.silu(
            self.node_in(torch.cat((static, occupancy, level[..., None], blocked[..., None]), -1))
        )
        for linear, norm in zip(self.updates, self.norms, strict=True):
            padded = F.pad(nodes, (0, 0, 0, 1))
            gathered = padded.index_select(1, flat_neighbors).unflatten(1, x.board.neighbors.shape)
            messages = gathered.sum(2) * inverse
            nodes = norm(nodes + F.silu(linear(torch.cat((nodes, messages), -1))))
        valid = (inverse != 0).to(static.dtype)
        board_mean = (nodes * valid).sum(1) / valid.sum(1).clamp_min(1)
        pieces = occupancy.transpose(1, 2)
        holdings = torch.bmm(pieces, nodes) / pieces.sum(-1, keepdim=True).clamp_min(1)
        public_seats = x.seats.unsqueeze(0)
        seats = F.silu(
            self.seat_in(torch.cat((public_seats, holdings), -1)) + self.seat_position(seat_ids)
        )
        context = x.context.unsqueeze(0)
        state = F.silu(self.state_in(torch.cat((context, seats.flatten(1), board_mean), -1)))
        seat_state = torch.cat((state[:, None].expand_as(seats), seats), -1)
        wins = self.value(seat_state).squeeze(-1)

        menu = x.actions.unsqueeze(0)
        locations, partners = x.locations.unsqueeze(0), x.partners.unsqueeze(0)
        targets = F.pad(nodes, (0, 0, 0, 1))[0, locations]
        counterparties = F.pad(seats, (0, 0, 0, 1))[0, partners]
        actions = self.action_in(
            torch.cat(
                (menu, targets, counterparties, state[:, None].expand(-1, menu.shape[1], -1)), -1
            )
        )
        actions = actions + self.afterstate_encoder(
            actions,
            static,
            neighbors,
            owner,
            level,
            public_seats,
            context,
            menu,
            locations,
            partners,
        )
        scores = self.policy_score(actions).squeeze(-1)
        kinds = menu[..., : len(_KINDS)]
        groups = kinds.argmax(-1)
        maxima = scores.new_full((1, len(_KINDS)), -torch.inf).scatter_reduce(
            1, groups, scores, reduce="amax", include_self=True
        )
        maxima = maxima.masked_fill(~torch.isfinite(maxima), 0)
        centered = scores - maxima.gather(1, groups)
        sums = torch.zeros_like(maxima).scatter_add(1, groups, centered.exp())
        within = centered - sums.clamp_min(1).log().gather(1, groups)
        logits = within + (self.family(state) + maxima).gather(1, groups)
        return GraphOutput(logits[0], wins[0], state, actions, seat_state.flatten(1)[0])
