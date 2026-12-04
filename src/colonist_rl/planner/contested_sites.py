"""Public settlement-race features and a same-turn claim policy for V9."""

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

from ..consequences import PUBLIC_BUILD_COSTS
from ..settlement_sites import settlement_exclusion, settlement_site_distances
from .road_plan_value import board_production

SETTLE = "BUILD_SETTLEMENT"
ROAD = "BUILD_ROAD"
BANK = "MARITIME_TRADE"
COLUMNS = (
    "direct_exact",
    "direct_neighbor",
    "direct_hand",
    "road_hand",
    "direct_best_pips",
    "best_pips",
    "rivals",
    "site_pips",
    "port",
)
ORDINARY = {SETTLE, ROAD, BANK, "BUY_DEVELOPMENT_CARD", "END_TURN", "BUILD_CITY"}


@dataclass(frozen=True)
class Contest:
    site: int
    roads_needed: int
    features: tuple[float, ...]

    @property
    def direct_threat(self):
        return bool(self.features[0] or self.features[1])


def contests(view, sites=None):
    """Return reachable, currently vacant sites a rival could deny with zero or one road."""
    excluded = settlement_exclusion(view.board, view.buildings)
    own = settlement_site_distances(view, view.player_id, excluded)
    targets = own.keys() if sites is None else own.keys() & sites
    if not targets:
        return []
    layout = board_production(view.board)
    rivals = [
        (p, settlement_site_distances(view, p.player_id, excluded))
        for p in view.players
        if p.player_id != view.player_id and p.settlements_left
    ]
    result = []
    for site in sorted(targets):
        direct_exact = direct_neighbor = False
        direct_hand = road_hand = direct_pips = best_pips = threats = 0
        region = {site, *layout.edges_by_neighbor[site]}
        for rival, reach in rivals:
            blocking = region.intersection(reach)
            if not blocking:
                continue
            threats += 1
            cards = min(rival.resource_count, 10)
            for vertex in blocking:
                pips = int(layout.pips[vertex].sum())
                best_pips = max(best_pips, pips)
                if reach[vertex] == 0:
                    direct_exact |= vertex == site
                    direct_neighbor |= vertex != site
                    direct_hand = max(direct_hand, cards)
                    direct_pips = max(direct_pips, pips)
                else:
                    road_hand = max(road_hand, cards)
        if threats:
            result.append(
                Contest(
                    site,
                    own[site],
                    (
                        float(direct_exact),
                        float(direct_neighbor),
                        direct_hand / 5,
                        road_hand / 5,
                        direct_pips / 10,
                        best_pips / 10,
                        threats,
                        int(layout.pips[site].sum()) / 10,
                        float(site in layout.ports),
                    ),
                )
            )
    return result


@lru_cache(maxsize=1)
def model():
    data = json.loads(files(__package__).joinpath("contested_site_weights.json").read_text())
    if data["schema"] != "stac-round-denial/1" or tuple(data["columns"]) != COLUMNS:
        raise ValueError("incompatible settlement denial checkpoint")
    return data


def denial_probability(features):
    fit = model()
    score = fit["intercept"] + sum(w * x for w, x in zip(fit["weights"], features, strict=True))
    return 1 / (1 + math.exp(-score))


def site_quality(view, site):
    layout = board_production(view.board)
    return int(layout.pips[site].sum()) + 2 * (site in layout.ports)


def funded_claims(view, incumbent):
    """Map each claim executable this turn to its legal first action."""
    legal = view.legal_actions
    direct = {a.target: a for a in legal if a.kind == SETTLE}
    cost = PUBLIC_BUILD_COSTS[SETTLE]
    # A road can open the first vacant connected site even when the current
    # legal menu contains no settlement. Geometry is checked before selection.
    if all(h >= s + r for h, s, r in zip(view.hand, cost, PUBLIC_BUILD_COSTS[ROAD])):
        for action in sorted((a for a in legal if a.kind == ROAD), key=lambda a: a != incumbent):
            for site in view.board.edges[action.target]:
                direct.setdefault(site, action)
    if direct:
        return direct
    trades = [
        a
        for a in legal
        if a.kind == BANK
        and all(h - g + r >= n for h, g, r, n in zip(view.hand, a.give, a.receive, cost))
    ]
    if trades:
        trade = min(trades, key=lambda a: (sum(a.give), a != incumbent))
        excluded = settlement_exclusion(view.board, view.buildings)
        return {
            s: trade
            for s, d in settlement_site_distances(view, view.player_id, excluded).items()
            if d == 0
        }
    return {}


class LearnedContest:
    """Only redirect stock play toward a valuable claim that can be completed this turn."""

    def __init__(self):
        self.pending = None

    def choose(self, view, incumbent):
        if incumbent.kind not in ORDINARY:
            return incumbent
        if self.pending:
            turn, site = self.pending
            self.pending = None
            if view.context.turn_number == turn:
                claim = next(
                    (a for a in view.legal_actions if a.kind == SETTLE and a.target == site), None
                )
                if claim is not None:
                    return claim
        moves = funded_claims(view, incumbent)
        best, best_score = None, -math.inf
        for contest in contests(view, moves.keys()) if moves else ():
            site = contest.site
            move = moves[site]
            if move.kind == ROAD and not contest.roads_needed:
                continue
            risk = denial_probability(contest.features)
            quality = site_quality(view, site)
            if risk < model()["action_threshold"] or quality < 5:
                continue
            # Extra road/bank spending and giving up a city require stronger evidence.
            if incumbent.kind == "BUILD_CITY" and (risk < 0.25 or quality < 8):
                continue
            score = quality * (1 + 2 * risk) - 2 * (move.kind != SETTLE)
            if incumbent.kind == SETTLE and score <= site_quality(view, incumbent.target):
                continue
            if score > best_score or (score == best_score and move == incumbent):
                best, best_score = (site, move), score
        if best is None:
            return incumbent
        site, move = best
        if move.kind != SETTLE:
            self.pending = (view.context.turn_number, site)
        return move
