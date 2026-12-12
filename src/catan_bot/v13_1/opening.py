"""V13.1 experimental snake draft and first-road evaluation.

All weights are heuristics in production pip units. A route is one paid road
away after the free placement. Its availability is a forecast, never a claim
that a rival has particular cards or will choose a particular site.
"""

from collections import Counter

from ..board import RulesConfig
from ..contracts import RESOURCES, Action, Observation
from ..planner.draft_opening import _site_pips
from ..planner.opening_position_value import FEATURE_NAMES, opening_slate
from ..settlement_sites import settlement_exclusion


class _Draft:
    def __init__(self, view: Observation):
        self.view = view
        board = view.board
        self.pips = _site_pips(board)
        self.ports = {v: port for port in board.ports for v in port.vertices}
        self.open = [set() for _ in board.vertices]
        self.exclusion = [{v} for v in range(len(board.vertices))]
        occupied = {r.edge for r in view.roads}
        for edge, (a, b) in enumerate(board.edges):
            self.exclusion[a].add(b)
            self.exclusion[b].add(a)
            if edge not in occupied:
                self.open[a].add(b)
                self.open[b].add(a)
        self.available = set(range(len(board.vertices))) - settlement_exclusion(
            board, view.buildings
        )
        self.owned = {b.vertex for b in view.buildings if b.owner == view.player_id}
        self.tips = set()
        self.threats = {}
        counts = Counter(b.owner for b in view.buildings)
        # After our settlement, earlier seats have placed exactly once in
        # both halves of the snake. Browser seat IDs need not be draft order.
        for road in view.roads:
            ends = board.edges[road.edge]
            if road.owner == view.player_id:
                self.tips.update(set(ends) - self.owned)
                continue
            income = self.income(b.vertex for b in view.buildings if b.owner == road.owner)
            speed = min(income[:2]) + (2 if counts[road.owner] == 1 else 0)
            for end in ends:
                for site in self.open[end] & self.available:
                    self.threats[site] = max(self.threats.get(site, 0), speed)

    def income(self, vertices):
        return tuple(map(sum, zip(*(self.pips[v] for v in vertices), strict=True)))

    def _frontier(self, tips, available, production):
        sites = set().union(*(self.open[tip] for tip in tips)) & available
        scores = {}
        for site in sites:
            pips = self.pips[site]
            value = sum(pips) + sum(min(2, n) for n, have in zip(pips, production) if not have)
            port = self.ports.get(site)
            if port:
                supply = (
                    sum(production)
                    if port.resource is None
                    else production[RESOURCES.index(port.resource)]
                )
                value += supply * (1 / port.ratio - 1 / 4)
            # A rival settling next door also closes the destination.
            races = self.exclusion[site] & self.threats.keys() & available
            if races:
                lead = max(self.threats[r] for r in races) - min(production[:2])
                value *= max(0.2, min(0.85, 0.55 - lead * 0.07))
            scores[site] = value
        if not scores:
            return 0.0
        # A pair that violates distance cannot support two expansions.
        return max(
            score + 0.5 * max((scores[v] for v in sites - self.exclusion[site]), default=0)
            for site, score in scores.items()
        )

    def frontier(self, site, tips):
        available = self.available.copy()
        owned = self.owned.copy()
        if site is not None:
            available -= self.exclusion[site]
            owned.add(site)
        production = self.income(owned)

        # Discount, rather than erase, sites vulnerable to later draft picks.
        # Each remaining opponent places twice if still undrafted, once if
        # already picked. Our own return choice is evaluated when observed.
        current = available.copy()
        prior = len(self.view.buildings) - int(site is None)
        pending = 6 - prior if len(owned) == 1 else 7 - prior
        for _ in range(pending):
            if not available:
                break
            pick = max(available, key=lambda v: (sum(self.pips[v]), self.view.board.vertices[v]))
            available -= self.exclusion[pick]
        # The free road is committed before any of these later placements.
        # Compare forecasts for the same tip before maximizing over roads.
        def forecast(tip):
            committed = self.tips | {tip}
            now = self._frontier(committed, current, production)
            if not pending:
                return now
            return 0.4 * now + 0.6 * self._frontier(committed, available, production)

        return max(map(forecast, tips), default=0.0)

    def settlement(self, native):
        def score(candidate):
            site = candidate.action.target
            features = dict(zip(FEATURE_NAMES, candidate.features, strict=True))
            access = self.frontier(site, self.open[site])
            # Replace the recipe baseline's uncontested single-site bonus.
            # Without good expansion, favor repeatable two-grain/three-ore income.
            city = features["city_rate"] * max(0, 1 - access / 10)
            return (
                candidate.recipe_score - 0.2 * features["frontier_pips"] + 0.4 * access + 2 * city
            )

        slate = opening_slate(self.view, native, include_remaining=True)
        # Avoid sacrificing a high-yield placement on speculative access.
        floor = sum(self.pips[native.target]) - 1
        best = max((c for c in slate if sum(self.pips[c.action.target]) >= floor), key=score)
        return best.action if score(best) > score(slate[0]) + 2 else native

    def road(self, native):
        def score(action):
            tips = set(self.view.board.edges[action.target]) - self.owned
            return self.frontier(None, tips)

        best = max(self.view.legal_actions, key=score)
        return best if score(best) > score(native) + 1 else native


def choose_opening(view: Observation, native: Action) -> Action:
    """Keep native on close calls, nonstandard games and non-setup menus."""
    kind = {"BUILD_INITIAL_SETTLEMENT": "BUILD_SETTLEMENT", "BUILD_INITIAL_ROAD": "BUILD_ROAD"}.get(
        view.context.kind
    )
    if (
        kind is None
        or view.context.actor != view.player_id
        or view.rules != RulesConfig.standard()
        or native not in view.legal_actions
        or len(view.legal_actions) < 2
        or any(a.kind != kind or a.target is None for a in view.legal_actions)
    ):
        return native
    draft = _Draft(view)
    if kind == "BUILD_ROAD":
        return draft.road(native) if draft.owned else native
    if len(draft.owned) >= 2:
        return native
    # opening_slate checks identity because it preserves original menu objects.
    incumbent = view.legal_actions[view.legal_actions.index(native)]
    selected = draft.settlement(incumbent)
    return native if selected == native else selected
