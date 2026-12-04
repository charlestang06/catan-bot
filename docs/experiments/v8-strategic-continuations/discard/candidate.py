"""Once-per-game retained-hand choice and optional public scoring continuation."""

import runpy
from itertools import product
from pathlib import Path

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import _initial_projection
from colonist_rl.planner.road_building_finish import find_road_building_finish
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from colonist_rl.planner.turn_win_search import search_turn_win

HERE = Path(__file__).resolve().parent
PRIOR = runpy.run_path(str(HERE.parents[1] / "v8-mid-late-priorities/discard/audit.py"))
builds, prices = PRIOR["scoring_builds"], PRIOR["prices"]
PRIORITY = {"BUILD_CITY": 2, "BUILD_SETTLEMENT": 1, "BUILD_ROAD": 0}


def rates(view):
    homes = [b.vertex for b in view.buildings if b.owner == view.player_id]
    return maritime_ratios(board_production(view.board).ports, homes).tolist()


def choose(view):
    targets = builds(view)
    if not targets:
        return None
    before = view.hand
    size = sum(before) - sum(before) // 2
    bank = _initial_projection(view).bank_lower
    ratios = rates(view)
    scorer = HeuristicPolicy()
    best = None
    for hand in product(*(range(n + 1) for n in before)):
        if sum(hand) != size:
            continue
        for kind, exchanges in prices(hand, before, bank, ratios, targets).items():
            rank = (
                1 + int(kind == "BUILD_ROAD"),
                -exchanges,
                scorer._utility(view, hand),
                hand,
                PRIORITY[kind],
            )
            if best is None or rank > best[0]:
                best = rank, hand, kind, exchanges
    if best is None:
        return None
    _, hand, kind, exchanges = best
    pips = board_production(view.board).pips
    site = min(targets[kind], key=lambda t: (0 if kind == "BUILD_ROAD" else -pips[t].sum(), t))
    ctx = view.context
    return {
        "version": ctx.version,
        "turn": ctx.turn_number,
        "turn_owner": ctx.turn_owner,
        "due": ctx.turn_number + (view.player_id - ctx.turn_owner) % len(view.players),
        "own_points": view.own_victory_points,
        "before": list(before),
        "retained_goal": list(hand),
        "kind": kind,
        "target": site,
        "planned_exchanges": exchanges,
        "bank_before": list(bank),
        "rates": ratios,
        "discards": [],
        "retained_actual": None,
        "retained_named_build": False,
        "first_window_fundable": None,
        "completed": False,
        "actual_exchanges": [],
        "suppressed_offer": False,
        "stop": None,
    }


def route_action(view, goal):
    # Verify affordability of the complete route before making its first payment.
    kind, target = goal["kind"], goal["target"]
    if target not in builds(view).get(kind, []):
        return None
    for action in view.legal_actions:
        if (action.kind, action.target) == (kind, target):
            return action
    hand, bank, ratios = view.hand, _initial_projection(view).bank_lower, rates(view)
    cost = PUBLIC_BUILD_COSTS[kind]
    if not prices(hand, hand, bank, ratios, [kind]):
        return None
    valid = []
    for act in view.legal_actions:
        if act.kind != "MARITIME_TRADE":
            continue
        give = next(i for i, x in enumerate(act.give) if x)
        get = next(i for i, x in enumerate(act.receive) if x)
        if hand[give] - cost[give] < act.give[give] or hand[get] >= cost[get]:
            continue
        after = tuple(h - g + r for h, g, r in zip(hand, act.give, act.receive, strict=True))
        updated_bank = tuple(b + g - r for b, g, r in zip(bank, act.give, act.receive, strict=True))
        if prices(after, after, updated_bank, ratios, [kind]):
            valid.append((act.give[give], give, get, act))
    return min(valid, key=lambda item: item[:3])[-1] if valid else None


class DiscardPolicy(PlannerPolicy):
    def __init__(self, arm):
        super().__init__()
        self.arm = arm
        self.goal = None
        self.skip_through = -1
        self.fired = False
        self.waiting = False

    def _window(self, view):
        c = view.context
        return (
            self.goal is not None
            and c.turn_number == self.goal["due"]
            and c.kind == "PLAY_TURN"
            and c.actor == c.turn_owner == view.player_id
            and c.has_rolled
            and not c.free_roads
            and c.offer is None
        )

    def propose(self, view):
        if (
            self.arm == "follow"
            and self.waiting
            and self._window(view)
            and route_action(view, self.goal)
        ):
            stock = super().propose(view)
            self.goal["suppressed_offer"] |= stock is not None
            return None
        return super().propose(view)

    def act(self, view):
        stock = super().act(view)
        ctx = view.context
        if stock.kind == "DISCARD_RESOURCE":
            if (
                self.goal is None
                and ctx.version > self.skip_through
                and view.own_victory_points >= 4
            ):
                self.skip_through = ctx.version + sum(view.hand) // 2 - 1
                assert ctx.discard_remaining in (0, sum(view.hand) // 2)
                self.goal = choose(view)
            if self.goal and self.goal["retained_actual"] is None:
                g = self.goal
                assert ctx.version == g["version"] + len(g["discards"])
                move = stock
                keep = g["retained_goal"]
                if self.arm != "stock":
                    permitted = [
                        a
                        for a in view.legal_actions
                        if view.hand[RESOURCES.index(a.resource)]
                        > keep[RESOURCES.index(a.resource)]
                    ]
                    move = stock if stock in permitted else permitted[0]
                    self.fired |= move is not stock
                g["discards"].append(move.resource)
                if len(g["discards"]) == sum(g["before"]) // 2:
                    remaining = list(view.hand)
                    remaining[RESOURCES.index(move.resource)] -= 1
                    assert self.arm == "stock" or remaining == keep
                    g["retained_actual"] = remaining
                    g["retained_named_build"] = bool(
                        prices(remaining, g["before"], g["bank_before"], g["rates"], [g["kind"]])
                    )
                    self.waiting = True
                return move
            return stock
        if not self.waiting or not self._window(view):
            return stock
        g = self.goal
        route = route_action(view, g)
        if g["first_window_fundable"] is None:
            g["first_window_fundable"] = route is not None
        move = stock
        if self.arm == "follow" and route is not None:
            if stock is not route and (
                immediate_win_action(view) is not None
                or self._finisher.certified_action is stock
                or find_road_building_finish(view)
                or (view.own_victory_points >= 7 and search_turn_win(view).proof is not None)
            ):
                g["stop"] = "stock_finish"
                self.waiting = False
            else:
                move = route
                self.fired |= move is not stock
        elif self.arm == "follow":
            g["stop"] = "no_feasible_route"
            self.waiting = False
        if move.kind == "MARITIME_TRADE":
            g["actual_exchanges"].append({"give": list(move.give), "receive": list(move.receive)})
        if (move.kind, move.target) == (g["kind"], g["target"]) and route is not None:
            g["completed"] = True
            g["stop"] = "scoring_build"
            self.waiting = False
        elif move.kind == "END_TURN":
            g["stop"] = g["stop"] or "ended_turn"
            self.waiting = False
        return move
