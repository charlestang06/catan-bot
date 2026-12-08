"""Experimental four-player policy trained from one participant's observations."""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn
from torch.nn import functional as F

from .contracts import RESOURCES, Observation, TradeOffer
from .graph_inputs import NODE_DIM, graph_features
from .policy import CONTEXT_DIM, KINDS, context_features
from .trades import validate_trade_offer

_KINDS = (*KINDS, "PROPOSE_TRADE")
_ACTION_DIM = len(_KINDS) + 4 * len(RESOURCES)
_BOUND_DIM = 2 * len(RESOURCES) + 2  # resource bounds, evidence present, exact hand


@dataclass
class SeatGraphOutput:
    """Seat columns start with the observer and proceed clockwise."""

    logits: torch.Tensor  # [candidates], in menu order followed by optional offers
    win_logits: torch.Tensor  # [4], winner from this observed position
    action_win_logits: torch.Tensor  # [candidates, 4], winner after each candidate
    aux_logits: torch.Tensor  # [candidates, 5], resources at first ordinary own post-roll decision
    memory: torch.Tensor  # [4, hidden_size], to retain only for this observer's next view


def _bounds(view, order):
    """Distinguish an unconstrained hand, a tracked range, and an exactly known hand."""
    beliefs = {entry.player_id: entry for entry in view.beliefs}
    counts = {player.player_id: player.resource_count for player in view.players}
    rows = []
    for seat in order:
        if seat == view.player_id:
            lower = upper = view.hand
            present = exact = True
        elif seat in beliefs:
            belief = beliefs[seat]
            lower, upper = belief.lower, belief.upper
            present, exact = True, belief.exact
        else:
            lower = (0,) * len(RESOURCES)
            upper = (counts[seat],) * len(RESOURCES)
            present, exact = False, counts[seat] == 0
        rows.append([*(v / 10 for v in lower + upper), float(present), float(exact)])
    return rows


def _menu_inputs(view, offsets, offers):
    vertex_offset, edge_offset, player_nodes = offsets
    spatial_count = len(view.board.tiles) + len(view.board.vertices) + len(view.board.edges)
    candidates = (*view.legal_actions, *offers)
    features, locations, partners = [], [], []
    for action in candidates:
        # The last spatial and seat rows are zero padding for inapplicable targets.
        target = spatial_count
        if isinstance(action, TradeOffer):
            if (
                view.context.free_roads
                or view.context.kind not in ("PLAY_TURN", "TURN")
                or not validate_trade_offer(action, view, view.context)
            ):
                raise ValueError("outgoing offer must be legal for the current observer")
            kind, partner = "PROPOSE_TRADE", action.recipient
            give, receive, resource, second = action.give, action.receive, None, None
        else:
            kind, partner, resource, second = (
                action.kind,
                action.partner,
                action.resource,
                action.second_resource,
            )
            give, receive = action.give, action.receive
            if kind in ("ACCEPT_TRADE", "REJECT_TRADE") and view.context.offer is not None:
                offer = view.context.offer
                give, receive = offer.for_player(view.player_id)
                partner = offer.proposer if view.player_id == offer.recipient else offer.recipient
            if action.target is not None:
                offset = {
                    "BUILD_ROAD": edge_offset,
                    "PLAY_ROAD_BUILDING": edge_offset,
                    "MOVE_ROBBER": 0,
                }.get(kind, vertex_offset)
                target = offset + action.target
        if kind not in _KINDS:
            raise ValueError(f"unsupported seat-graph action {kind}")
        if partner is not None and partner not in player_nodes:
            raise ValueError("action partner is outside the table")
        row = [0.0] * len(_KINDS)
        row[_KINDS.index(kind)] = 1.0
        row.extend(v / 4 for v in give + receive)
        row.extend(float(r == resource) for r in RESOURCES)
        row.extend(float(r == second) for r in RESOURCES)
        features.append(row)
        locations.append(target)
        partners.append(4 if partner is None else (partner - view.player_id) % 4)
    return features, locations, partners


class SeatGraphPolicy(nn.Module):
    """A spatial message-passing network with recurrent, interacting tokens for all four seats.

    Four seat queries attend to the board, retain separate memory rows and attend to
    one another. Legal actions read their location, trade/robbery partner and acting
    seat. One shared head scores each seat's chances after each candidate. Pass
    memory only between chronological views from the same player in the same game.
    """

    def __init__(self, hidden_size=48):
        super().__init__()
        if type(hidden_size) is not int or hidden_size < 1:
            raise ValueError("hidden_size must be a positive integer")
        self.hidden_size = hidden_size
        self.node_in = nn.Linear(NODE_DIM, hidden_size)
        self.belief_in = nn.Linear(_BOUND_DIM, hidden_size)
        self.relative_seat = nn.Embedding(4, hidden_size)
        self.graph_layers = nn.ModuleList(nn.Linear(2 * hidden_size, hidden_size) for _ in range(2))
        self.graph_norms = nn.ModuleList(nn.LayerNorm(hidden_size) for _ in self.graph_layers)
        self.board_attention = nn.MultiheadAttention(hidden_size, num_heads=1, batch_first=True)
        self.context_in = nn.Linear(CONTEXT_DIM + 2, hidden_size)
        self.recurrent = nn.GRUCell(hidden_size, hidden_size)
        self.seat_attention = nn.MultiheadAttention(hidden_size, num_heads=1, batch_first=True)
        self.seat_norm = nn.LayerNorm(hidden_size)
        self.action_in = nn.Linear(_ACTION_DIM + 3 * hidden_size, hidden_size)
        self.win = nn.Linear(hidden_size, 1)
        self.win_key = nn.Linear(hidden_size, hidden_size)
        self.actor = nn.Linear(hidden_size, 1)
        self.aux = nn.Linear(hidden_size, len(RESOURCES))

    @property
    def device(self):
        return self.node_in.weight.device

    def _encode(self, view, memory):
        order = tuple((view.player_id + i) % 4 for i in range(4))
        if (
            view.rules.player_count != 4
            or len(view.players) != 4
            or {p.player_id for p in view.players} != set(order)
            or view.player_id not in range(4)
        ):
            raise ValueError("seat-graph policy requires seats 0 through 3")
        raw, links, offsets = graph_features(view, self.device, dtype=self.node_in.weight.dtype)
        positions = torch.arange(4, device=self.device)
        seat_indices = raw.new_tensor([offsets[2][seat] for seat in order], dtype=torch.long)
        # Observations can serialize player records in any order. Seat IDs identify the ring.
        raw[seat_indices, 36] = positions.to(raw.dtype) / 4
        extra = self.belief_in(raw.new_tensor(_bounds(view, order))) + self.relative_seat(positions)
        nodes = self.node_in(raw).index_add(0, seat_indices, extra)
        source, target = links
        degrees = torch.bincount(target, minlength=len(nodes)).clamp_min(1).unsqueeze(1)
        for linear, norm in zip(self.graph_layers, self.graph_norms, strict=True):
            neighbors = torch.zeros_like(nodes).index_add(0, target, nodes[source]) / degrees
            nodes = norm(nodes + F.silu(linear(torch.cat((nodes, neighbors), dim=-1))))
        spatial = nodes[:-4]
        seats = nodes[seat_indices]
        board, _ = self.board_attention(seats, spatial, spatial, need_weights=False)
        context = torch.cat(
            (
                context_features(view, self.device).to(raw.dtype),
                raw.new_tensor([float(view.bank is not None), view.context.turn_number / 100]),
            )
        )
        if memory is not None and memory.shape != seats.shape:
            raise ValueError("observer memory must have shape [4, hidden_size]")
        memory = self.recurrent(seats + board + self.context_in(context), memory)
        interaction, _ = self.seat_attention(memory, memory, memory, need_weights=False)
        return spatial, offsets, self.seat_norm(memory + interaction), memory

    def forward(self, view: Observation, memory=None, *, offers: tuple[TradeOffer, ...] = ()):
        spatial, offsets, seats, memory = self._encode(view, memory)
        rows, locations, partners = _menu_inputs(view, offsets, offers)
        actions = spatial.new_tensor(rows).reshape(-1, _ACTION_DIM)
        location_indices = torch.tensor(locations, device=self.device, dtype=torch.long)
        partner_indices = torch.tensor(partners, device=self.device, dtype=torch.long)
        locations = F.pad(spatial, (0, 0, 0, 1))[location_indices]
        partners = F.pad(seats, (0, 0, 0, 1))[partner_indices]
        actions = F.silu(
            self.action_in(
                torch.cat((actions, locations, partners, seats[0].expand(len(rows), -1)), dim=-1)
            )
        )
        win_logits = self.win(seats).squeeze(-1)
        action_win_logits = win_logits + actions @ self.win_key(seats).T * self.hidden_size**-0.5
        logits = self.actor(actions).squeeze(-1) + action_win_logits.log_softmax(-1)[:, 0]
        return SeatGraphOutput(logits, win_logits, action_win_logits, self.aux(actions), memory)

    def forward_history(self, views, *, offers=()):
        """Evaluate an ordered trajectory of one observer; only the final view needs a menu."""
        if not views:
            raise ValueError("need a nonempty history")
        final = views[-1]
        previous_version, memory = -1, None
        for index, view in enumerate(views):
            if (
                view.player_id != final.player_id
                or view.board != final.board
                or view.context.version <= previous_version
            ):
                raise ValueError("history must be chronological for one observer on one board")
            if index < len(views) - 1:
                memory = self._encode(view, memory)[-1]
            previous_version = view.context.version
        return self(final, memory, offers=offers)

    @torch.no_grad()
    def act(self, view, memory=None, *, deterministic=True):
        if not view.legal_actions:
            raise ValueError("a policy decision requires legal actions")
        out = self(view, memory)
        index = (
            out.logits.argmax()
            if deterministic
            else torch.distributions.Categorical(logits=out.logits).sample()
        )
        return view.legal_actions[int(index)], out.memory.detach()
