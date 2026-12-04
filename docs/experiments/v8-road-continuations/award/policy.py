"""Compare an award road's affordable continuations under legal rival responses."""

import sys
from pathlib import Path

import numpy as np

PREVIOUS = Path(__file__).resolve().parents[2] / "v8-tactical-decisions/roads"
sys.path.insert(0, str(PREVIOUS))
from completed_funding import CompletedFunding

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Building, Road
from colonist_rl.planner.public_turn_planner import _initial_projection
from colonist_rl.planner.road_award_defense import _hand_bounds, _holder, _lengths, _trail
from colonist_rl.planner.road_plan_value import ROLLS, board_production, maritime_ratios
from colonist_rl.race_ssl import _per_roll
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites

ROAD = np.array(PUBLIC_BUILD_COSTS["BUILD_ROAD"])
COSTS = {
    "hold": np.zeros(5, dtype=int),
    "settle": np.array(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]),
    "city": np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"]),
}
HORIZONS = (2, 4)


def funding(view):
    """Common future production, finite public bank and competing uses of each hand."""
    n = len(ROLLS)
    seat = view.player_id
    hands = np.array(
        [
            np.asarray(view.hand) - ROAD if p.player_id == seat else _hand_bounds(view, p)[1]
            for p in view.players
        ]
    )
    hands = np.broadcast_to(hands, (n, *hands.shape)).copy()
    bank = np.tile(np.array(_initial_projection(view).bank_lower) + ROAD, (n, 1))
    production = np.zeros((13, 4, 5), dtype=int)
    for p in view.players:
        production[2:, p.player_id] = _per_roll(view, p.player_id)
    ports = board_production(view.board).ports
    ratios = [
        maritime_ratios(ports, [b.vertex for b in view.buildings if b.owner == p.player_id])
        for p in view.players
    ]
    masks = {}
    for i in range(4 * max(HORIZONS)):
        gain = production[ROLLS[:, i]]
        demand = gain.sum(axis=1)
        gain = gain * (demand <= bank)[:, None, :]
        hands += gain
        bank -= gain.sum(axis=1)
        if i + 1 not in [4 * h for h in HORIZONS]:
            continue
        for p in view.players:
            owner = p.player_id
            for count in range(3):
                for kind, cost in COSTS.items():
                    delta = hands[:, owner] - count * ROAD - cost
                    missing = np.maximum(-delta, 0)
                    can_trade = (np.maximum(delta, 0) // ratios[owner]).sum(axis=1)
                    masks[(i + 1) // 4, owner, count, kind] = (missing <= bank).all(axis=1) & (
                        can_trade >= missing.sum(axis=1)
                    )
    return masks


def road_sets(view, buildings, roads, seat, count):
    """Legal networks containing zero, one, or two additional roads, each counted once."""
    level = {(): roads}
    for depth in range(count + 1):
        following = {}
        for additions, network in level.items():
            yield additions, network
            if depth < count:
                for edge in connectable_road_edges(view.board, buildings, network, seat):
                    key = tuple(sorted((*additions, edge)))
                    if key not in following:
                        following[key] = (*network, Road(edge, seat))
        level = following


def rival_replies(view, root_roads):
    """Consider each single opponent who can take or remove the award before we respond."""
    seat = view.player_id
    lengths = _lengths(view.board, view.buildings, root_roads, view.players)
    yield None, 0, "hold", view.buildings, root_roads, lengths, seat
    for rival in view.players:
        p = rival.player_id
        if p == seat:
            continue
        blockers = tuple(sorted(b.vertex for b in view.buildings if b.owner != p))
        base_edges = [r.edge for r in root_roads if r.owner == p]
        limit = min(2, rival.roads_left)
        if len(base_edges) + limit > lengths[seat]:
            for additions, network in road_sets(view, view.buildings, root_roads, p, limit):
                if not additions:
                    continue
                trail = _trail(view.board, tuple(sorted((*base_edges, *additions))), blockers)
                if trail > lengths[seat]:
                    yield (
                        p,
                        len(additions),
                        "hold",
                        view.buildings,
                        network,
                        {**lengths, p: trail},
                        p,
                    )
        if rival.settlements_left:
            for site in connected_settlement_sites(view.board, view.buildings, root_roads, p):
                buildings = (*view.buildings, Building(site, p))
                new = _lengths(view.board, buildings, root_roads, view.players)
                holder = _holder(new, seat)
                if holder != seat:
                    yield p, 0, "settle", buildings, root_roads, new, holder


def continuations(view, buildings, roads, lengths, incumbent):
    """Best attainable board payoff by exact road bill and building type."""
    seat = view.player_id
    own = view.players[seat]
    board = board_production(view.board)
    pips = board.pips.sum(axis=1)
    cut_vertices = {v for r in roads if r.owner != seat for v in view.board.edges[r.edge]}
    blockers = tuple(sorted(b.vertex for b in buildings if b.owner != seat))
    own_edges = [r.edge for r in roads if r.owner == seat]
    cities = [b.vertex for b in buildings if b.owner == seat and b.level == 1 and own.cities_left]
    best = {}
    for additions, network in road_sets(view, buildings, roads, seat, min(2, own.roads_left - 1)):
        trail = _trail(view.board, tuple(sorted((*own_edges, *additions))), blockers)
        new = {**lengths, seat: trail}
        holder = _holder(new, incumbent)
        count = len(additions)
        moves = [("hold", None)]
        if cities:
            moves.append(("city", max(cities, key=lambda s: (pips[s], -s))))
        if own.settlements_left:
            moves.extend(
                ("settle", s)
                for s in connected_settlement_sites(view.board, buildings, network, seat)
            )
        for kind, site in moves:
            after = holder
            if kind == "settle" and site in cut_vertices:
                after = _holder(
                    _lengths(view.board, (*buildings, Building(site, seat)), network, view.players),
                    holder,
                )
            payoff = 2 * (after == seat)
            if site is not None:
                payoff += 1 + float(pips[site]) / 36
            old = best.get((count, kind))
            if old is None or payoff > old[0]:
                best[count, kind] = (payoff, site, after == seat)
    return best


def evaluate(view, edge, masks):
    roads = (*view.roads, Road(edge, view.player_id))
    worst = {h: np.full(len(ROLLS), np.inf) for h in HORIZONS}
    with_award = {h: np.ones(len(ROLLS), dtype=bool) for h in HORIZONS}
    site_votes = {h: np.full(len(ROLLS), -1, dtype=int) for h in HORIZONS}
    threats = 0
    for rival, n, kind, buildings, network, lengths, holder in rival_replies(view, roads):
        active = {
            h: np.ones(len(ROLLS), dtype=bool) if rival is None else masks[h, rival, n, kind]
            for h in HORIZONS
        }
        if not any(a.any() for a in active.values()):
            continue
        threats += rival is not None
        best = continuations(view, buildings, network, lengths, holder)
        for h in HORIZONS:
            score = np.full(len(ROLLS), -1.0)
            has_award = np.zeros(len(ROLLS), dtype=bool)
            projected_site = np.full(len(ROLLS), -1, dtype=int)
            for (count, buy), (utility, site, held) in best.items():
                better = masks[h, view.player_id, count, buy] & (utility > score)
                score[better], has_award[better] = utility, held
                projected_site[better] = site if buy == "settle" else -1
            worse = active[h] & (score < worst[h])
            worst[h][worse], with_award[h][worse] = score[worse], has_award[worse]
            site_votes[h][worse] = projected_site[worse]
    by_site = np.concatenate(list(site_votes.values()))
    values, counts = np.unique(by_site[by_site >= 0], return_counts=True)
    return {
        "edge": edge,
        "value": float(np.mean([a.mean() for a in worst.values()])),
        "award_fraction": [float(with_award[h].mean()) for h in HORIZONS],
        "fundable_displacing_replies": threats,
        "projected_settlement": int(values[np.argmax(counts)]) if len(values) else None,
        "settlement_choices": int(sum(counts)),
    }


class RetentionPolicy(CompletedFunding):
    def __init__(self, *, shadow=False):
        super().__init__(shadow=True)
        self.passive = shadow

    def act(self, view):
        stock = super().act(view)
        if self.decisions or not self.menus or self.menus[-1]["version"] != view.context.version:
            return stock
        root = self.menus[-1]
        if root["status"] in ("protected", "protect_scoring_continuation"):
            return stock
        receipts = {row["edge"]: row for row in root["funded_points"]}
        base = receipts[stock.target]
        root["site_only_edge"] = root["selected"]
        root.update(status="insufficient_advantage", selected=stock.target)
        root.pop("target", None)
        feasible = [
            e
            for e, r in receipts.items()
            if r["actor_owns_award"]
            and r["points_immediately"] == root["own"] + 2
            and r["points_after_funded_builds"] >= base["points_after_funded_builds"]
        ]
        masks = funding(view)
        prices = [evaluate(view, e, masks) for e in sorted(feasible)]
        root["continuations"] = prices
        top = max(p["value"] for p in prices)
        winners = [p for p in prices if abs(p["value"] - top) < 1e-10]
        old = next(p for p in prices if p["edge"] == stock.target)
        if len(winners) != 1 or top - old["value"] < 0.05:
            return stock
        best = winners[0]
        edge = best["edge"]
        root.update(status="switch", selected=edge, target=best["projected_settlement"])
        if self.passive:
            return stock
        self.decisions.append(root)
        self.stats["fired"] += 1
        return next(a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
