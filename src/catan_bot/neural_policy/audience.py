"""Learn a production quote's audience and the choice among willing trading partners."""

from dataclasses import dataclass

import numpy as np
import torch

MASKS = ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1))
WIDTH = 68


@dataclass
class AudienceInput:
    features: torch.Tensor
    eligible: torch.Tensor
    order: tuple


def public_features(view, give, receive, remaining, possible):
    from .graph import _board

    if view.context.actor != view.player_id or view.context.turn_owner != view.player_id:
        raise ValueError("audience features require the actual proposer's observation")
    b = _board(view.board)
    production = np.zeros((4, 5))
    blocked = set(view.board.tile_vertices[view.robber_tile]) if view.robber_tile >= 0 else set()
    for building in view.buildings:
        income = b.production[b.vertex_offset + building.vertex]
        if building.vertex in blocked:
            income = income - b.production[view.robber_tile]
        production[building.owner] += building.level * income
    players = {p.player_id: p for p in view.players}
    beliefs = {p.player_id: p for p in view.beliefs}
    actor = view.player_id
    order = tuple((actor + i) % 4 for i in range(1, 4))

    def public(p):
        return [
            p.victory_points / 10,
            p.resource_count / 15,
            p.development_count / 8,
            p.roads_left / 15,
            p.settlements_left / 5,
            p.cities_left / 4,
            p.longest_road / 10,
            p.played_knights / 5,
            float(p.has_longest_road),
            float(p.has_largest_army),
        ]

    own = [
        *public(players[actor]),
        *(np.array(view.hand) / 8),
        *(production[actor] / 5),
        *(np.array(give) / 2),
        *(np.array(receive) / 2),
        remaining / 3,
        view.context.turn_number / 100,
        view.own_victory_points / 10,
    ]
    rows = []
    for seat in order:
        belief = beliefs.get(seat)
        cards = np.array(
            [belief.expected, belief.lower, belief.upper, belief.variance]
            if belief
            else [[0] * 5] * 4
        )
        rows.append([*own, *public(players[seat]), *(production[seat] / 5), *(cards.flatten() / 8)])
    return AudienceInput(
        torch.tensor(rows, dtype=torch.float32), torch.tensor([s in possible for s in order]), order
    )
