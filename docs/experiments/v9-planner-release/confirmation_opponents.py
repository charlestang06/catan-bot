"""Opponent constructors used in the two 336-board V9 confirmation fields."""

import random

from catanatron.players.value import ValueFunctionPlayer

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES, TradeOffer
from colonist_rl.greedy_no_trade import GreedyNoTrade
from colonist_rl.incoming_trade_risk import hand_after_trade
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.planner.policy import V9PlannerBase
from colonist_rl.planner.v9_planning import PlanningMixin
from colonist_rl.planner.v9_presets import v9_policy_type
from colonist_rl.planner.v9_trade import TradeMixin
from colonist_rl.settlement_sites import connected_settlement_sites
from tools.opening_opponent_pool import PROFILES, DraftOpponent


class Shopper(V9PlannerBase):
    """Request one missing card, then act on the purchase that motivated the offer."""

    def __init__(self):
        super().__init__(exact_trades=False)
        self.utility = HeuristicPolicy(0)
        self.goal = None
        self.quoted_turn = None

    def propose(self, view):
        self.goal = None
        self.quoted_turn = view.context.turn_number
        legal = {a.kind for a in view.legal_actions}
        seat = view.player_id
        cities = sum(b.owner == seat and b.level == 2 for b in view.buildings)
        if "BUILD_CITY" in legal and cities < 2:
            return None
        player = next(p for p in view.players if p.player_id == seat)
        can_settle = player.settlements_left and connected_settlement_sites(
            view.board, view.buildings, view.roads, seat
        )
        # Upper bound includes the six playable non-Knight cards that may have left play.
        seen = 6 + sum(p.development_count + p.played_knights for p in view.players)
        goals = (
            ("BUILD_SETTLEMENT", can_settle),
            ("BUY_DEVELOPMENT_CARD", seen < sum(view.rules.development_cards)),
        )
        for goal, available in goals:
            if not available or goal in legal:
                continue
            cost = PUBLIC_BUILD_COSTS[goal]
            ask = tuple(max(n - h, 0) for h, n in zip(view.hand, cost, strict=True))
            if sum(ask) != 1:
                continue
            want = ask.index(1)
            candidates = []
            for i, (held, required) in enumerate(zip(view.hand, cost, strict=True)):
                if held <= required:
                    continue
                give = tuple(int(i == j) for j in range(len(RESOURCES)))
                after = hand_after_trade(view.hand, give, ask)
                for belief in view.beliefs:
                    recipient = belief.player_id
                    if recipient not in view.context.eligible_partners or not belief.upper[want]:
                        continue
                    rank = (
                        belief.lower[want] >= 1,
                        self.utility._utility(view, after),
                        belief.expected[want] - min(1, belief.expected[i]),
                        -recipient,
                        -i,
                    )
                    candidates.append((rank, recipient, give))
            if candidates:
                _, recipient, give = max(candidates)
                self.goal = goal
                return TradeOffer(
                    f"proxy-{view.context.version}-{recipient}", seat, recipient, give, ask
                )
        return None

    def act(self, view):
        ctx = view.context
        if ctx.kind == "PLAY_TURN" and ctx.has_rolled and not ctx.free_roads:
            if self.goal and self.quoted_turn == ctx.turn_number:
                choices = [a for a in view.legal_actions if a.kind == self.goal]
                self.goal = None
                if choices:
                    if choices[0].kind == "BUILD_SETTLEMENT":
                        return max(choices, key=lambda a: self.utility._production(view, a.target))
                    return choices[0]
            cities = sum(b.owner == view.player_id and b.level == 2 for b in view.buildings)
            choices = [a for a in view.legal_actions if a.kind == "BUILD_CITY"]
            if cities < 2 and view.own_victory_points < 7 and choices:
                return max(choices, key=lambda a: self.utility._production(view, a.target))
        return super().act(view)


class Fallible(HeuristicPolicy):
    def act(self, view):
        ctx = view.context
        if (
            len(view.legal_actions) > 1
            and ctx.kind == "PLAY_TURN"
            and ctx.has_rolled
            and not ctx.free_roads
            and self.rng.random() < 0.22
        ):
            return self.rng.choice(view.legal_actions)
        return super().act(view)


class NativeValueRival:
    """The referee gives only this historical opponent a copy of the native state."""

    def __init__(self, env, seat, seed):
        self.env = env
        self.seat = seat
        self.rng = random.Random(seed)
        self.player = ValueFunctionPlayer(env.game.state.colors[seat])

    def act(self, view):
        if view.player_id != self.seat:
            raise ValueError("native rival invoked on the wrong seat")
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        if view.context.kind == "TRADE_RESPONSE":
            return next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        if view.context.kind == "DISCARD":
            resource = self.rng.choices(RESOURCES, weights=view.hand, k=1)[0]
            return next(a for a in view.legal_actions if a.resource == resource)
        game = self.env.game.copy()
        game.playable_actions = list(game.playable_actions)
        game.random = game.state.random = self.rng
        legal = {a: a for a in view.legal_actions}
        options = [a for a in game.playable_actions if self.env._convert(a) in legal]
        return legal[self.env._convert(self.player.decide(game, options))]


class Combined(TradeMixin, PlanningMixin, V9PlannerBase):
    pass


class Greedy:
    def __init__(self):
        self.act = GreedyNoTrade().select_action


def make_policy(role, seed, seat, env):
    # The "v8", loose, shopper, combined and tournament roles in these experiments
    # predate the separation of V9-era opening defaults from the legacy V8 preset.
    if role in PROFILES:
        return DraftOpponent(role)
    constructors = {
        "v8": V9PlannerBase,
        "loose": lambda: V9PlannerBase(exact_trades=False),
        "human": lambda: HumanTournamentPolicy(return_survival=True),
        "shopper": Shopper,
        "combined": Combined,
        "simple": lambda: HeuristicPolicy(seed),
        "fallible": lambda: Fallible(seed),
        "greedy": Greedy,
        "native_vf": lambda: NativeValueRival(env, seat, seed),
    }
    if role in constructors:
        return constructors[role]()
    presets = {"v9": "v9-directed", "robber": "v9-robber", "value": "v9-neural-value"}
    return v9_policy_type(presets[role])()
