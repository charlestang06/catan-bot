"""Once per game, compare buying a card with protecting a specific settlement."""

import runpy
from pathlib import Path

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner.road_plan_value import (
    HORIZON,
    ROAD_COST,
    ROLLS,
    SETTLEMENT_COST,
    board_production,
    first_affordable,
    maritime_ratios,
)
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parents[1] / "v8-expansion-choice/card-forks/full-games/candidate.py"
CardFirstPlanner = runpy.run_path(str(REFERENCE))["CardFirstPlanner"]
CARD_COST = np.asarray(PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
UNREACHED = 9  # The second future four-player own turn is eight rolls away.


def _economy(view, board, seat):
    """Public production after 0–8 rolls, and the rates at the seat's owned ports."""
    owned = [building for building in view.buildings if building.owner == seat]
    by_roll = np.zeros_like(board.by_site_and_roll[0])
    for building in owned:
        by_roll += building.level * board.by_site_and_roll[building.vertex]
    tile = view.board.tiles[view.robber_tile]
    if tile.number:
        blocked = view.board.tile_vertices[view.robber_tile]
        lost = sum(building.level for building in owned if building.vertex in blocked)
        by_roll[tile.number, RESOURCES.index(tile.resource)] -= lost
    produced = np.cumsum(by_roll[ROLLS[:, :8]], axis=1)
    income = np.concatenate([np.zeros_like(produced[:, :1]), produced], axis=1)
    ratios = maritime_ratios(board.ports, (building.vertex for building in owned))
    return income, ratios


def _buy_roll(holdings, cost, ratios, turns):
    """Earliest roll after which this seat may buy, or 9 if it misses the deadline."""
    first = first_affordable(holdings[:, turns, :], cost, ratios)
    rolls = np.full(len(first), UNREACHED)
    found = first != HORIZON
    rolls[found] = np.asarray(turns)[first[found]]
    return rolls


def forecast(view, target):
    """Evaluate the remaining site budget and rival one-road races from public inputs."""
    board = board_production(view.board)
    income, ratios = _economy(view, board, view.player_id)
    own = _buy_roll(income + np.asarray(view.hand) - CARD_COST, SETTLEMENT_COST, ratios, [0, 4, 8])
    paths = len(own)
    blocked = settlement_exclusion(view.board, view.buildings)
    denial_sites = {target, *board.edges_by_neighbor[target]}
    direct_rivals, one_road_rivals, unknown_hand_rivals = [], [], []
    earliest_denial = np.full(paths, UNREACHED)
    for rival in view.players:
        seat = rival.player_id
        if seat == view.player_id:
            continue
        distances = settlement_site_distances(view, seat, blocked)
        distance = min((distances.get(vertex, 2) for vertex in denial_sites), default=2)
        if distance == 0:
            direct_rivals.append(seat)
        if distance != 1:
            continue
        one_road_rivals.append(seat)
        hands = possible_trade_hands(view, seat)
        if not hands:
            unknown_hand_rivals.append(seat)
            continue
        # Stratify the archived public hand support independently of future game chance.
        ranks = (((np.arange(paths) * 13 + 7 * seat) % paths) + 0.5) / paths
        sampled = np.asarray(hands)[(ranks * len(hands)).astype(int)]
        rival_income, rival_ratios = _economy(view, board, seat)
        offset = (seat - view.player_id) % 4
        rival_roll = _buy_roll(
            rival_income + sampled[:, None, :],
            SETTLEMENT_COST + ROAD_COST,
            rival_ratios,
            [offset, offset + 4],
        )
        earliest_denial = np.minimum(earliest_denial, rival_roll)
    recovered = int(np.sum(own < UNREACHED))
    safe = 0 if direct_rivals or unknown_hand_rivals else int(np.sum(own < earliest_denial))
    if direct_rivals:
        reason = "direct_rival"
    elif unknown_hand_rivals:
        reason = "unknown_rival_hand"
    elif 2 * recovered < paths:
        reason = "slow_recovery"
    elif 2 * safe < paths:
        reason = "one_road_race"
    else:
        reason = "recoverable"
    return {
        "target": target,
        "accept": reason == "recoverable",
        "reason": reason,
        "paths": paths,
        "pay_now": int(np.sum(own == 0)),
        "pay_by_one": int(np.sum(own <= 4)),
        "pay_by_two": recovered,
        "safe_by_two": safe,
        "direct_rivals": direct_rivals,
        "one_road_rivals": one_road_rivals,
        "unknown_hand_rivals": unknown_hand_rivals,
    }


class ConditionalCardPlanner(CardFirstPlanner):
    """Evaluate the reference card switch exactly once and keep stock on a veto."""

    def __init__(self):
        super().__init__()
        self.identity += "+conditional"
        self.opportunities = []
        self._selected_at_opportunity = None

    def act(self, view):
        if self.opportunities:
            if (
                view.context.version == self._changed_view.context.version
                and view == self._changed_view
            ):
                return next(a for a in view.legal_actions if a == self._selected_at_opportunity)
            return super().act(view)
        selected = super().act(view)
        if self._changed_view is None:
            return selected
        record = self.decisions[0]
        target = record["stock"]["target"]
        prediction = forecast(view, target)
        if not prediction["accept"]:
            selected = next(
                a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a.target == target
            )
            self.decisions.clear()
            del self.stats["fired"]
            self.stats["kept"] += 1
        self._selected_at_opportunity = selected
        record["forecast"] = prediction
        record["selected"] = {"kind": selected.kind, "target": selected.target}
        self.opportunities.append(record)
        return selected
