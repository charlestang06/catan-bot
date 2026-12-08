"""TSVRN9's published v89w search behind the production V9 market."""
from collections import Counter
from copy import copy
from functools import lru_cache
from hashlib import sha256
import importlib
from pathlib import Path
import random
import sys
import time

from catanatron.models.enums import RESOURCES

from .._environment import setting
from ..contracts import Action
from ..dynamic_market import QuoteRequest
from ..dynamic_trade_policy import DynamicTradePolicy

V89W = "tsvrn9-v89w"
COMMIT = "d8f15330c14ecf7e63a310407adc2b6e7b18c265"
MODEL = "web/public/models/v89w.bin"
MODEL_HASH = "085374c3a099098a16c8ac800c74ba12dae2676c3c9c01f7cdf64ac6c96987f2"
SEARCH = (2, 3, 99, 40, 0, 0)


def home():
    default = Path(__file__).resolve().parents[3] / "runs/tsvrn9-upstream"
    return Path(setting("CATAN_BOT_V89W_HOME", default)).resolve()


def identity():
    root = home()
    files = {name: sha256((root / name).read_bytes()).hexdigest()
             for name in (MODEL, "catan_engine.so", "rust_bridge.py", "value_net.py",
                          "catan_env.py", "fast_copy.py")}
    if files[MODEL] != MODEL_HASH:
        raise ValueError("v89w model does not match the published export")
    return {"upstream_commit": COMMIT, "files": files, "search": list(SEARCH)}


@lru_cache(maxsize=1)
def runtime(root):
    sys.path.insert(0, str(root))
    try:
        bridge = importlib.import_module("rust_bridge")
        importlib.import_module("fast_copy").uninstall()
        blob = (root / MODEL).read_bytes()
        if sha256(blob).hexdigest() != MODEL_HASH:
            raise ValueError("v89w model hash mismatch")
        engine = bridge.catan_engine
        return bridge, engine, engine.ValueNet(blob, 1051, 512)
    finally:
        sys.path.pop(0)


def estimate_hand(state, seat, total, funded):
    """Spread unknown cards by production as in upstream's JSettlers bridge."""
    color = state.colors[seat]
    production = [0.0] * 5
    for kind, multiplier in (("SETTLEMENT", 1), ("CITY", 2)):
        for node in state.buildings_by_color[color][kind]:
            for resource, amount in state.board.map.node_production[node].items():
                production[RESOURCES.index(resource)] += multiplier * amount
    unknown = total - sum(funded)
    if unknown < 0:
        raise ValueError("visible funding exceeds public hand size")
    denominator = sum(production)
    shares = ([unknown * value / denominator for value in production]
              if denominator else [unknown, 0, 0, 0, 0])
    whole = [int(value) for value in shares]
    order = sorted(range(5), key=lambda r: shares[r] - whole[r], reverse=True)
    for r in order[:unknown - sum(whole)]:
        whole[r] += 1
    return [a + b for a, b in zip(whole, funded)]


class V89wPlayer(DynamicTradePolicy):
    def __init__(self, env, seat):
        self.env = env
        self.seat = seat
        self.bridge, self.engine, self.net = runtime(home())
        self.spent = set()
        self.turn = None
        self.cached = None
        self.last_post = None
        self.counts = Counter()
        self.times = {}

    def _state(self, view, phase=None, quote=None, willing=()):
        game = copy(self.env.game)
        state = game.state = copy(game.state)
        state.spent_offers = sorted(self.spent)
        ctx = self.bridge.ctx_for(game)
        spec = self.bridge.state_spec(game, ctx)
        spec.update(current_player=self.seat, current_trade=[0] * 11,
                    acceptees=[False] * 4, is_resolving_trade=phase is not None)
        if phase is not None:
            spec.update(prompt=phase, current_trade=[*quote.give, *quote.receive, quote.proposer],
                        acceptees=[p in willing for p in range(4)])
        if view.context.kind == "DISCARD":
            spec["prompt"] = "DISCARD"
            spec["discard_counts"][self.seat] = view.context.discard_remaining

        # Replace private referee information before passing the state to search.
        pool = [14, 2, 2, 2, 5]
        for p in view.players:
            i = p.player_id
            for d, count in enumerate(spec["played"][i]):
                pool[d] -= count
            if i == self.seat:
                for d, count in enumerate(view.development):
                    pool[d] -= count
                continue
            funded = (quote.give if quote and i == quote.proposer else
                      quote.receive if quote and i in willing else (0,) * 5)
            spec["hand"][i] = estimate_hand(state, i, p.resource_count, funded)
            spec["devs"][i] = [p.development_count, 0, 0, 0, 0]
            spec["owned_at_start"][i] = [False] * 5
            spec["actual_vp"][i] = p.victory_points
        spec["bank"] = [max(0, 19 - sum(hand[r] for hand in spec["hand"])) for r in range(5)]
        pool = [d for d, count in enumerate(pool) for _ in range(count)]
        random.Random(view.context.turn_number * 131 + view.context.turn_owner).shuffle(pool)
        spec["dev_deck"] = pool[:view.development_cards_remaining]
        return self.engine.State.from_spec(ctx.map, spec), self.bridge.layout(ctx), ctx

    def _decision(self, view, kind, *, offer=False, phase=None, quote=None, willing=()):
        start = time.perf_counter()
        state, layout, ctx = self._state(view, phase, quote, willing)
        if phase is None:
            result = state.ranked_vnet_trades(self.net, layout, *(SEARCH if offer else (2, 0, 0, 0, 0, 0)))
        else:
            result = state.trade_action(layout, self.net)
        self.times.setdefault(kind, []).append(1000 * (time.perf_counter() - start))
        return result, ctx

    def _convert(self, result, ctx):
        if result[0] == "DISCARD_RESOURCE":
            return Action("DISCARD_RESOURCE", resource=RESOURCES[result[1]])
        state = self.env.game.state
        return self.env._convert(self.bridge.uncanon(
            result, state.colors[self.seat], ctx, list(state.colors)
        ))

    def _ordinary(self, view, ranked, ctx):
        for index, result in enumerate(ranked):
            action = self._convert(result, ctx)
            if action in view.legal_actions:
                if index:
                    self.counts["ranked_legal_alternative"] += 1
                return action
        raise RuntimeError(f"v89w has no ranked legal action during {view.context.kind}")

    def act(self, view):
        if view.context.kind == "TRADE_RESPONSE":
            if len(view.legal_actions) == 1:
                self.counts["unfunded_replies"] += 1
                return view.legal_actions[0]
            result, _ = self._decision(view, "reply", phase="DECIDE_TRADE", quote=view.context.offer)
            self.counts[result[0]] += 1
            return next(action for action in view.legal_actions if action.kind == result[0])
        if self.cached is not None and self.cached[0] == view.context.version:
            return self.cached[1]
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        return self._ordinary(view, *self._decision(view, "ordinary"))

    def propose_quote(self, view, history):
        if self.turn != view.context.turn_number:
            self.spent.clear()
            self.turn = view.context.turn_number
            self.last_post = None
        if self.last_post is not None:
            give, receive, prior_deals = self.last_post
            if len(history.settled) == prior_deals:
                self.spent.add(give + receive)
            self.last_post = None

        ranked, ctx = self._decision(view, "proposal_search", offer=True)
        for index, result in enumerate(ranked):
            if result[0] == "OFFER_TRADE":
                give, receive = map(self.bridge.unpack_bundle, result[1:3])
                audience = tuple(p for p in view.context.eligible_partners
                                 if (p, give, receive) not in history.declined)
                if audience:
                    self.last_post = give, receive, len(history.settled)
                    self.counts["posted"] += 1
                    return QuoteRequest(audience, give, receive)
            else:
                action = self._convert(result, ctx)
                if action in view.legal_actions:
                    if index:
                        self.counts["ranked_legal_alternative"] += 1
                    self.cached = view.context.version, action
                    return None
        raise RuntimeError(f"v89w has no ranked legal action during {view.context.kind}")

    def choose_partner(self, view, quote, willing):
        result, _ = self._decision(view, "settlement", phase="DECIDE_ACCEPTEES",
                                   quote=quote, willing=willing)
        self.counts[result[0]] += 1
        if result[0] == "CONFIRM_TRADE":
            if result[1] not in willing:
                raise RuntimeError("v89w selected an unwilling partner")
            return result[1]
        return None

    def diagnostics(self):
        return {"counts": dict(self.counts), "decision_ms": self.times}
