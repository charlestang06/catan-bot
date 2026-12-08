"""A shared conditional decoder over the native quote, audience, reply, partner and discard menus."""

import torch
from torch import nn

from .audience import MASKS


class MarketHead(nn.Module):
    def __init__(self, inputs, width=64):
        super().__init__()
        self.shared = nn.Sequential(
            nn.LayerNorm(inputs),
            nn.Linear(inputs, 2 * width),
            nn.SiLU(),
            nn.Linear(2 * width, width),
            nn.SiLU(),
        )
        self.gate = nn.Linear(width, 1)
        self.price = nn.Sequential(nn.Linear(46, width), nn.SiLU(), nn.Linear(width, width))
        self.price_bias = nn.Linear(width, 1)
        self.people = nn.Sequential(
            nn.Linear(68 + width, width), nn.SiLU(), nn.Linear(width, width), nn.SiLU()
        )
        self.membership = nn.Linear(width, 1)
        self.group = nn.Sequential(nn.Linear(3 * width + 1, width), nn.SiLU(), nn.Linear(width, 1))
        self.partner = nn.Linear(width, 1)
        self.no_partner = nn.Linear(width, 1)
        self.reply = nn.Linear(width, 1)
        self.discard = nn.Linear(width, 5)
        self.register_buffer("groups", torch.tensor(MASKS, dtype=torch.bool), persistent=False)

    def terms(self, z, price, valid):
        represented = self.price(price)
        logits = (
            self.price_bias(represented).squeeze(-1)
            + (z[:, None] * represented).sum(-1) / z.shape[-1] ** 0.5
        )
        return logits.masked_fill(~valid, -1e8)

    def partners_and_groups(self, z, public, eligible):
        seats = self.people(torch.cat((public, z[:, None].expand(-1, 3, -1)), dim=-1))
        weights = self.groups.to(seats.dtype)
        picked = torch.einsum("ki,bih->bkh", weights, seats)
        left = (seats * eligible[:, :, None]).sum(1)[:, None] - picked
        size = weights.sum(1)[None, :, None].expand(len(z), -1, -1) / 3
        zall = z[:, None].expand(-1, len(weights), -1)
        group = self.group(torch.cat((zall, picked, left, size), dim=-1)).squeeze(-1)
        group = group + torch.einsum("ki,bi->bk", weights, self.membership(seats).squeeze(-1))
        possible = (~self.groups[None] | eligible[:, None, :]).all(-1)
        partner = self.partner(seats).squeeze(-1).masked_fill(~eligible, -1e8)
        return group.masked_fill(~possible, -1e8), torch.cat((partner, self.no_partner(z)), dim=1)


class MoveHead(nn.Module):
    """Rank legal moves by adding a bounded learned correction to their pretrained scores."""

    def __init__(self, width=48):
        super().__init__()
        self.state = nn.Sequential(nn.LayerNorm(width), nn.Linear(width, 48), nn.SiLU())
        self.action = nn.Sequential(nn.LayerNorm(width), nn.Linear(width, 48))
        self.rank = nn.Sequential(nn.SiLU(), nn.Linear(48, 1))

    def forward(self, graph, prior):
        state = self.state(graph.state)
        delta = self.rank(self.action(graph.options) + state[:, None]).squeeze(-1)
        return prior + 2.0 * torch.tanh(delta[0] / 2.0)
