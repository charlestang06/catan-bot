"""Public upper bound on points available without a new non-building source."""

from __future__ import annotations

from dataclasses import dataclass

from ..board import RulesConfig
from ..contracts import Observation


@dataclass(frozen=True)
class BuildingPointCeiling:
    buildings: int
    known_hidden: int
    awards: int

    @property
    def with_known(self) -> int:
        """Upper bound assuming the player retains all currently held awards."""
        return self.buildings + self.known_hidden + self.awards

    @property
    def needs_another_source(self) -> bool:
        """Whether the standard ten-point target exceeds the upper bound."""
        return self.with_known < 10


def _independent_size(nodes: set[int], neighbors: list[set[int]]) -> int | None:
    """König's theorem for the standard board's bipartite vertex graph."""
    colors = {}
    for vertex in sorted(nodes):
        if vertex in colors:
            continue
        colors[vertex] = 0
        queue = [vertex]
        for current in queue:
            for other in sorted(neighbors[current] & nodes):
                if other not in colors:
                    colors[other] = 1 - colors[current]
                    queue.append(other)
                elif colors[current] == colors[other]:
                    return None
    matching = {}

    def augment(vertex, visited):
        for other in sorted(neighbors[vertex] & nodes):
            if other in visited:
                continue
            visited.add(other)
            if other not in matching or augment(matching[other], visited):
                matching[other] = vertex
                return True
        return False

    for vertex in colors:
        if colors[vertex] == 0:
            augment(vertex, set())
    return len(nodes) - len(matching)


def building_point_ceiling(view: Observation) -> BuildingPointCeiling | None:
    """Bound the focal score from buildings and already held non-building VP.

    Existing pieces stay in place. Empty edges remain available, and road
    inventory and resource costs are relaxed. Only standard post-setup
    observations support this proof.
    """
    if view.rules != RulesConfig.standard() or view.context.kind in (
        "BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD", "SETUP_SETTLEMENT", "SETUP_ROAD",
    ):
        return None
    seat = view.player_id
    player = next(p for p in view.players if p.player_id == seat)
    own = {b.vertex: b.level for b in view.buildings if b.owner == seat}
    rival = {b.vertex for b in view.buildings if b.owner != seat}
    occupied = set(own) | rival
    neighbors = [set() for _ in view.board.vertices]
    traversable = [set() for _ in view.board.vertices]
    road_owners = {r.edge: r.owner for r in view.roads}
    sources = set(own)
    for edge, (a, b) in enumerate(view.board.edges):
        neighbors[a].add(b)
        neighbors[b].add(a)
        owner = road_owners.get(edge)
        if owner in (None, seat) and a not in rival and b not in rival:
            traversable[a].add(b)
            traversable[b].add(a)
        if owner == seat:
            sources.update({a, b} - rival)
    queue = sorted(sources)
    for vertex in queue:
        for other in sorted(traversable[vertex] - sources):
            sources.add(other)
            queue.append(other)
    sites = {v for v in sources - occupied if not neighbors[v] & occupied}
    extra = _independent_size(sites, neighbors)
    if extra is None:
        return None
    city_cap = sum(level == 2 for level in own.values()) + player.cities_left
    sites_cap = min(len(own) + extra, city_cap + player.settlements_left
                    + sum(level == 1 for level in own.values()))
    buildings = sites_cap + min(sites_cap, city_cap)
    awards = 2 * (player.has_longest_road + player.has_largest_army)
    if player.victory_points != sum(own.values()) + awards:
        return None
    return BuildingPointCeiling(
        buildings=buildings,
        known_hidden=view.own_victory_points - player.victory_points,
        awards=awards,
    )
