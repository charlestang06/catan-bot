"""Price both the intended settlement and the alternative after each paid road."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "roads"))
from player import RaceRoad, after_road, predict

from colonist_rl.contracts import RESOURCES, Building, Road
from colonist_rl.planner.destination_roads import _routes
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.planner.road_plan_value import (
    HORIZON,
    ROAD_COST,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    maritime_ratios,
    settlement_payment,
)

WINDOW = 6


def income_at(post, board, vertex):
    by_roll = board.by_site_and_roll[vertex].copy()
    tile = post.board.tiles[post.robber_tile]
    if tile.number and vertex in post.board.tile_vertices[post.robber_tile]:
        by_roll[tile.number, RESOURCES.index(tile.resource)] -= 1
    return by_roll


def prices(post, primary, secondary):
    """Fund primary then secondary on 32 common paths, accounting for acquired roads and ports."""
    seat = post.player_id
    first, second = primary["site"], secondary["site"]
    board = board_production(post.board)
    own = [b for b in post.buildings if b.owner == seat]
    homes = [b.vertex for b in own]
    production = sum(b.level * income_at(post, board, b.vertex) for b in own)
    holdings = np.asarray(post.hand) + _own_turn_income(production)
    # The chosen first edge has already been paid in this state.
    path = primary["route"][1:]
    costs = SETTLEMENT_COST + len(path) * ROAD_COST
    now, left = settlement_payment(holdings, costs, maritime_ratios(board.ports, homes))
    first_limit = post.players[seat].roads_left
    assert len(path) <= first_limit
    next_roads = (*post.roads, *(Road(e, seat) for e in path))
    first_built = replace(
        post, roads=next_roads, buildings=(*post.buildings, Building(first, seat, 1))
    )
    compatible = second not in board.edges_by_neighbor[first]
    second_path = None
    later = np.full(len(now), HORIZON)
    if compatible and post.players[seat].settlements_left >= 2:
        paths = _routes(first_built, min(3, first_limit - len(path))).get(second)
        if paths:
            second_path = paths[0]
            added_income = _own_turn_income(income_at(post, board, first))
            idx = np.minimum(now, HORIZON - 1)
            vectors = holdings + added_income
            after = left[:, None, :] + vectors - vectors[np.arange(len(now)), idx, None, :]
            after[np.arange(HORIZON)[None, :] < now[:, None]] = -100
            later, _ = settlement_payment(
                after,
                SETTLEMENT_COST + len(second_path) * ROAD_COST,
                maritime_ratios(board.ports, (*homes, first)),
            )
    p_first, p_second = (predict(post, v) for v in (first, second))

    def value(v):
        return 1 + float(sum(board.pips[v])) / 18 + 0.15 * (v in board.ports)

    payoff1, payoff2 = value(first), value(second)
    q1, q2 = p_first["rival_first"], p_second["rival_first"]

    def discount(turn):
        return np.maximum(0, 1 - turn / (WINDOW + 1))

    survive1 = 1 - q1 * np.minimum(now / 2, 1)
    survive2 = 1 - q2 * np.minimum(later / 2, 1)
    first_value = float(np.mean(discount(now) * survive1)) * payoff1
    second_value = float(np.mean(discount(later) * survive1 * survive2)) * payoff2
    first_secure = float(np.mean((now <= 2) * survive1))
    kept_second = float(np.mean((later <= 2) * survive1 * survive2)) if compatible else first_secure
    concession = 0.5 * (payoff1 * q1 * (1 - first_secure) + payoff2 * q2 * (1 - kept_second))
    return {
        "first_site": first,
        "second_site": second,
        "compatible": compatible,
        "second_path": second_path,
        "first_funded_by_six": float(np.mean(now <= WINDOW)),
        "both_funded_by_six": float(np.mean(later <= WINDOW)),
        "first_rival": q1,
        "second_rival": q2,
        "first_exact": p_first["own_exact"],
        "second_exact": p_second["own_exact"],
        "first_value": first_value,
        "second_value": second_value,
        "rival_concession": concession,
        "value": first_value + 0.75 * second_value - concession,
    }


class PairRoad(RaceRoad):
    def __init__(self, *, shadow=False, only_version=None):
        super().__init__(shadow=True, only_version=only_version)
        self.passive = shadow

    def act(self, view):
        if self.stopped:
            return super().act(view)
        stock = super().act(view)
        if not self.menus or self.menus[-1]["version"] != view.context.version:
            return stock
        root = self.menus[-1]
        self.stopped = False
        root["single_site_selected"] = root["selected"]
        root.update(status="kept", selected=stock.target, pairs=[])
        root.pop("target", None)
        root.pop("route", None)
        current = next((c for c in root["options"] if c["edge"] == stock.target), None)
        if current is None:
            return stock
        race = _PublicRace(view)
        legal = {a.target: a for a in view.legal_actions if a.kind == "BUILD_ROAD"}
        after_stock = after_road(view, race._project_root(stock))
        candidates = []
        for c in root["options"]:
            if (
                c["edge"] == stock.target
                or c["site"] == current["site"]
                or c["value"] + 2 < current["value"]
            ):
                continue
            altview = after_road(view, race._project_root(legal[c["edge"]]))
            keep = prices(after_stock, current, c)
            divert = prices(altview, c, current)
            risk = max(
                keep["first_rival"],
                keep["second_rival"],
                divert["first_rival"],
                divert["second_rival"],
            )
            delta = divert["value"] - keep["value"]
            row = {
                "edge": c["edge"],
                "keep": keep,
                "redirect": divert,
                "risk": risk,
                "advantage": delta,
            }
            root["pairs"].append(row)
            if risk >= 0.08 and delta >= 0.12:
                candidates.append((delta, c))
        if not candidates:
            return stock
        _, best = max(candidates, key=lambda pair: (pair[0], -pair[1]["edge"]))
        root.update(
            status="switch", selected=best["edge"], target=best["site"], route=best["route"]
        )
        self.stopped = True
        if self.passive:
            return stock
        self.stats["fired"] += 1
        self.decisions.append(root)
        tracker = self.destination_plan
        previous = tracker.target
        tracker.target, tracker.route, tracker.source = (
            best["site"],
            tuple(best["route"]),
            "expansion",
        )
        tracker._alternate = None
        tracker._last_view = view
        tracker._record(stock, legal[best["edge"]], previous, "pair_race_to_destination")
        return legal[best["edge"]]
