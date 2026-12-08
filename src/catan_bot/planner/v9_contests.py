"""Classic V9 with an optional post-setup settlement priority."""

from collections import Counter

from ..consequences import PUBLIC_BUILD_COSTS
from ..settlement_sites import connected_settlement_sites
from .contested_sites import BANK, SETTLE, LearnedContest
from .road_plan_value import board_production
from .v9 import V9Policy

CARD = "BUY_DEVELOPMENT_CARD"


def _missing(hand, cost):
    return sum(max(0, need - held) for held, need in zip(hand, cost, strict=True))


def _fund_build(view, incumbent, kind, targets):
    if not targets:
        return incumbent
    layout = board_production(view.board)
    legal = [a for a in view.legal_actions if a.kind == kind and a.target in targets]
    if legal:
        return max(legal, key=lambda a: (layout.pips[a.target].sum(), a == incumbent))
    cost = PUBLIC_BUILD_COSTS[kind]
    exchanges = []
    for action in view.legal_actions:
        if action.kind == BANK:
            after = tuple(n - g + r for n, g, r in zip(view.hand, action.give, action.receive))
            if not _missing(after, cost):
                exchanges.append(action)
    if exchanges:
        return min(exchanges, key=lambda a: (sum(a.give), a != incumbent))
    if incumbent.kind == CARD and _missing(view.hand, cost) == 1:
        return next((a for a in view.legal_actions if a.kind == "END_TURN"), incumbent)
    return incumbent


def contested_settlement(view, incumbent):
    if incumbent.kind not in (CARD, BANK, "END_TURN", "BUILD_ROAD", SETTLE):
        return incumbent
    own = next(p for p in view.players if p.player_id == view.player_id)
    if not own.settlements_left:
        return incumbent
    sites = connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id)
    if not sites:
        return incumbent
    links = board_production(view.board).edges_by_neighbor
    threatened = set()
    for rival in view.players:
        if (
            rival.player_id != view.player_id
            and rival.settlements_left
            and rival.resource_count >= 3
        ):
            for v in connected_settlement_sites(
                view.board, view.buildings, view.roads, rival.player_id
            ):
                threatened.add(v)
                threatened.update(links[v])
    return _fund_build(view, incumbent, SETTLE, threatened.intersection(sites))


class ContestedSitePolicy(V9Policy):
    """The fixed public-connection rule used as the study comparator."""

    preset = "v9-contested-site"

    def __init__(self):
        super().__init__()
        self.identity += "+" + self.preset
        self.contest = None
        self.research_changes = Counter()

    def act(self, view):
        incumbent = super().act(view)
        ctx = view.context
        if ctx.kind != "PLAY_TURN" or not ctx.has_rolled or ctx.free_roads:
            return incumbent
        choose = self.contest.choose if self.contest is not None else contested_settlement
        move = choose(view, incumbent)
        if move == incumbent:
            return incumbent
        if self._finisher.certified_action is incumbent or self._safe(view):
            if self.contest is not None:
                self.contest.pending = None
            return incumbent
        self.research_changes[f"{incumbent.kind}->{move.kind}"] += 1
        return move


class LearnedContestPolicy(ContestedSitePolicy):
    """Use the fitted human site-denial model to choose and complete a claim."""

    preset = "v9-learned-contest"

    def __init__(self):
        super().__init__()
        self.contest = LearnedContest()
