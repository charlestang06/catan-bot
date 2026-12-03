"""Opt-in public opponents for opening-placement evaluation."""

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.opening_portfolios import OpeningPortfolio
from colonist_rl.settlement_sites import settlement_exclusion
from colonist_rl.strategy_controller import _port_gains, _vertex_pips

PROFILES = {
    "ore_wheat_sheep": ("knight_city", (1.0, 1.0, 2.0, 2.6, 2.8)),
    "wood_brick": ("expansion", (2.8, 2.8, 1.3, 1.4, 1.0)),
    "port": ("raw", (1.0, 1.0, 1.0, 1.0, 1.0)),
}


class DraftOpponent:
    def __init__(self, profile):
        continuation, self.weights = PROFILES[profile]
        self.profile = profile
        self.continuation = OpeningPortfolio(continuation)

    def act(self, view):
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        prompt = view.context.kind
        if prompt not in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            return self.continuation.act(view)

        pips = _vertex_pips(view, suppress_robber=False)
        owned = [b.vertex for b in view.buildings if b.owner == view.player_id]
        current = [sum(pips[v][i] for v in owned) for i in range(len(RESOURCES))]

        def site_score(vertex):
            production = [a + b for a, b in zip(current, pips[vertex], strict=True)]
            score = sum(
                weight * (min(n, 5) + 0.6 * max(n - 5, 0))
                for weight, n in zip(self.weights, production, strict=True)
            )
            if self.profile == "port":
                score += 2 * _port_gains(view, production).get(vertex, 0)
            return score

        if prompt == "BUILD_INITIAL_SETTLEMENT":
            return max(view.legal_actions, key=lambda a: (site_score(a.target), -a.target))

        adjacency = [set() for _ in view.board.vertices]
        for a, b in view.board.edges:
            adjacency[a].add(b)
            adjacency[b].add(a)
        blocked = {b.vertex for b in view.buildings}
        unavailable = settlement_exclusion(view.board, view.buildings)
        occupied_edges = {view.board.edges[road.edge] for road in view.roads}

        # Each legal setup road touches the just-placed settlement. Rank
        # distance-legal destinations reachable with one more unbuilt road.
        def road_score(action):
            a, b = view.board.edges[action.target]
            endpoint = b if a in blocked else a
            destinations = (
                v
                for v in adjacency[endpoint] - unavailable
                if tuple(sorted((endpoint, v))) not in occupied_edges
            )
            return max(map(site_score, destinations), default=-1), -action.target

        return max(view.legal_actions, key=road_score)
