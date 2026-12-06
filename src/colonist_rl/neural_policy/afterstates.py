"""Observable consequences of a candidate for a learned action embedding."""

import torch
from torch import nn
from torch.nn import functional as F

from ..consequences import PUBLIC_BUILD_COSTS
from ..policy import PHASES
from ..seat_graph import _KINDS

_K = len(_KINDS)
_I = {name: index for index, name in enumerate(_KINDS)}
_FEATURE_WIDTHS = (5, 20, 5, 11, 6, 12, 12, 5, 4, 1, 1, 1)


class AfterstateEncoder(nn.Module):
    """Learn how the same economic or spatial change matters in different states."""

    def __init__(self, hidden_size):
        super().__init__()
        self.register_buffer(
            "recipes",
            torch.tensor(list(PUBLIC_BUILD_COSTS.values()), dtype=torch.float32),
            persistent=False,
        )
        self.register_buffer(
            "cost_for_kind",
            torch.tensor(
                [PUBLIC_BUILD_COSTS.get(kind, (0,) * 5) for kind in _KINDS], dtype=torch.float32
            ),
            persistent=False,
        )
        self.embedding = nn.Sequential(
            nn.Linear(sum(_FEATURE_WIDTHS) + hidden_size, hidden_size),
            nn.SiLU(),
            nn.Linear(hidden_size, hidden_size),
        )

    def features(self, static, neighbors, owner, level, seats, context, menu, locations, partners):
        """Build each row from the existing masked graph, hand and public action terms.

        Resources after a proposed deal are conditional on acceptance. Dice, the stolen
        resource, and the identities of future development cards are never sampled here.
        """
        rows = torch.arange(len(static), device=static.device)[:, None]

        def adjacent(x):
            return F.pad(x, (0, 0, 0, 1))[rows.unsqueeze(-1), neighbors]

        def target(x):
            return F.pad(x, (0, 0, 0, 1))[rows, locations]

        kinds = menu[..., :_K]
        index = kinds.argmax(-1)
        road = kinds[..., _I["BUILD_ROAD"]]
        settlement = kinds[..., _I["BUILD_SETTLEMENT"]]
        city = kinds[..., _I["BUILD_CITY"]]
        propose = kinds[..., _I["PROPOSE_TRADE"]]
        exchange = propose + kinds[..., _I["MARITIME_TRADE"]] + kinds[..., _I["ACCEPT_TRADE"]]
        resources = menu[..., _K:].unflatten(-1, (4, 5))
        give, receive, first, second = resources.unbind(-2)

        vertex = static[..., 1].bool()
        edge = static[..., 2].bool()
        mine = (owner == 0) & vertex
        structures = mine.to(level.dtype) * level
        site_yields = static[..., 9:14] / 6  # Expected cards per roll, ignoring robber and bank.
        site_dice = static[..., 20:31]  # Number of adjacent productive hexes per token.
        site_ports = static[..., 14:20]  # Generic and resource-specific port privileges.
        setup_home = context[:, PHASES.index("BUILD_INITIAL_SETTLEMENT")].bool()
        setup_road = context[:, PHASES.index("BUILD_INITIAL_ROAD")].bool()
        free_roads = context[:, len(PHASES) + 3] > 0
        free = (setup_home[:, None] & settlement.bool()) | (
            (setup_road | free_roads)[:, None] & road.bool()
        )
        hand = seats[:, 0, 11:16].unsqueeze(1) * 10 - self.cost_for_kind[index] * (~free[..., None])
        hand = hand + 4 * (receive - give) * exchange[..., None]
        hand = hand - first * kinds[..., _I["DISCARD_RESOURCE"], None]
        hand = hand + (first + second) * kinds[..., _I["PLAY_YEAR_OF_PLENTY"], None]
        second_home = setup_home & (mine.sum(-1) == 1)
        adjacent_resources = adjacent(static[..., 4:9]).sum(-2)
        hand = hand + target(adjacent_resources) * (second_home[:, None] * settlement)[..., None]
        deficits = (self.recipes - hand.unsqueeze(-2)).clamp_min(0)

        added = (settlement + city).unsqueeze(-1)
        yields = (site_yields * structures[..., None]).sum(1)[:, None] + target(site_yields) * added
        dice = (site_dice * structures[..., None]).sum(1)[:, None] + target(site_dice) * added
        ports = (site_ports * mine[..., None]).amax(1).unsqueeze(1)
        ports = torch.maximum(ports, target(site_ports) * settlement[..., None])

        # Graph links alternate vertex–edge–vertex. A settlement needs the distance rule
        # at both endpoints of every incident edge. Enemy buildings terminate road traversal.
        occupied = vertex & (owner < 4)
        touches_building = edge & adjacent(occupied[..., None]).any(-2).squeeze(-1)
        open_site = vertex & ~occupied & ~adjacent(touches_building[..., None]).any(-2).squeeze(-1)
        site = torch.cat((open_site[..., None].to(level.dtype), site_yields, site_ports), -1)
        site = site * open_site[..., None]
        edge_sites = adjacent(site).amax(-2) * edge[..., None]
        traversable = edge & ((owner == 0) | (owner == 4))
        from_vertex = adjacent(edge_sites * traversable[..., None]).amax(-2)
        from_vertex = from_vertex * (vertex & (~occupied | mine))[..., None]
        further = adjacent(from_vertex).amax(-2) * edge[..., None]
        direct = target(edge_sites) * road[..., None]
        nearby = target(further) * road[..., None]
        connected = adjacent((edge & (owner == 0))[..., None]).any(-2).squeeze(-1) & open_site
        current_sites = connected.sum(-1)[:, None, None].expand_as(road[..., None]) / 5

        # A proposal can ask for cards the actor's observation gives the recipient
        # little chance of holding. Provide the shortfall under the public mean belief.
        partner_hand = F.pad(seats[..., 11:16], (0, 0, 0, 1))[rows, partners] * 10
        shortfall = (4 * receive - partner_hand).clamp_min(0) * propose[..., None]
        seats_index = torch.arange(4, device=static.device)
        housing = (owner[..., None] == seats_index) * (level * vertex)[..., None]
        blocked = adjacent(housing).sum(-2) * site_yields.sum(-1, keepdim=True)
        robber = target(blocked) * kinds[..., _I["MOVE_ROBBER"], None]
        uncertain_hand = (
            kinds[..., _I["ROLL"]]
            + kinds[..., _I["MOVE_ROBBER"]]
            + kinds[..., _I["PLAY_MONOPOLY"]]
            + kinds[..., _I["DISCARD"]]
        )
        return torch.cat(
            (
                hand / 5,
                deficits.flatten(-2) / 3,
                yields,
                dice / 3,
                ports,
                direct,
                nearby,
                shortfall / 3,
                robber,
                current_sites,
                propose[..., None],
                uncertain_hand[..., None],
            ),
            -1,
        )

    def forward(self, actions, *inputs):
        effects = self.features(*inputs)
        return self.embedding(torch.cat((actions, effects), -1))
