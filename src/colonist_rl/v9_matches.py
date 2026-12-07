"""Play the promoted V9 policy through the shared simulator evaluation loop."""

import random
import time
from collections import Counter

from .adapters.lanzenbrecher import LanzenTable
from .contracts import Action
from .dynamic_counteroffers import COUNTEROFFER_RULES, CounterMarket
from .dynamic_market import Market, QuoteRequest
from .dynamic_play import Negotiation
from .dynamic_trade_policy import DynamicTradePolicy
from .race_action_effects import _key
from .simulator import StepResult
from .trades import validate_trade_offer
from .training import _expired, _MatchDriver


class V9MatchDriver(_MatchDriver):
    """Present each invited seat with its own legal reply, including the focal seat."""

    def __init__(
        self, env, learner, seed, *args, public_market_actor=None, compact256=False,
        public_counter_market=False, **kwargs,
    ):
        self.lanzen = None
        self.compact256 = compact256
        self.public_counter_market = compact256 or public_counter_market
        self.market = (
            CounterMarket(env, public_counter_terms=True) if self.public_counter_market else Market(env)
        )
        self.public_market_actor = public_market_actor
        self.lanzen_seed = seed * 4 + learner
        try:
            super().__init__(env, learner, seed, *args, **kwargs)
        except BaseException:
            self.close()
            raise
        self.negotiation = None
        self.chance_seed = seed * 4 + learner
        deck = env.game.state.development_listdeck
        deck.sort()
        random.Random(_key(self.chance_seed, 2)).shuffle(deck)
        self.steals = Counter()
        self.focal_quote_seconds = []
        self.last_focal_deal_turn = None
        self.purchase_after_deal_turns = set()
        self.first_focal_city_turn = None

    def lanzen_seat(self, seat):
        if self.lanzen is None:
            self.lanzen = LanzenTable(self.env, self.lanzen_seed)
        return self.lanzen.seat(seat)

    def compact256_seat(self, seat):
        from .adapters.compact256 import CompactTable

        if not self.compact256:
            raise ValueError("Compact256 requires the public counteroffer market")
        if self.lanzen is None:
            self.lanzen = CompactTable(self.env, self.lanzen_seed)
        return self.lanzen.seat(seat)

    def catanrl_v2_seat(self):
        from .adapters.catanrl_v2 import CatanrlV2Worker

        if not hasattr(self, "catanrl_v2"):
            self.catanrl_v2 = CatanrlV2Worker(self.env)
        return self.catanrl_v2

    def close(self, winner=None):
        if hasattr(self, "catanrl_v2"):
            self.catanrl_v2.close()
        if self.lanzen is None:
            return {}
        table, self.lanzen = self.lanzen, None
        return table.close(winner)

    @property
    def view(self):
        if self.negotiation is not None:
            return self.negotiation.response_view
        return self.env.observe()

    def maybe_offer(self, *, deadline=None, focal_policy=None):
        if self.negotiation is not None or self.native_opponents or _expired(deadline):
            return
        actor = self.env.current_player
        policy = focal_policy if actor == self.learner else self.policies[actor]
        if not isinstance(policy, DynamicTradePolicy) and (
            self.public_market_actor is None or policy is not self.public_market_actor
        ):
            if self.public_counter_market and self.env.version + 2 > self.env.max_steps:
                return
            return super().maybe_offer(deadline=deadline, focal_policy=focal_policy)
        view = self.view
        ctx = view.context
        if (
            actor != ctx.turn_owner
            or ctx.kind != "PLAY_TURN"
            or Action("END_TURN") not in view.legal_actions
            or not ctx.has_rolled
            or ctx.free_roads
            or ctx.discard_remaining
            or ctx.offer is not None
            or not ctx.eligible_partners
            or not any(view.hand)
            or self.env.version + 2 > self.env.max_steps
        ):
            return
        history = self.market.history_for(view)
        if not history.remaining:
            return
        if actor == self.learner:
            start = time.perf_counter()
            request = policy.propose_quote(view, history)
            self.focal_quote_seconds.append(time.perf_counter() - start)
        else:
            request = policy.propose_quote(view, history)
        if request is None or _expired(deadline):
            return
        self._open_negotiation(view, request, policy, history)
        self.offers += 1
        self.focal_offers += actor == self.learner

    def _open_negotiation(self, view, request, policy, history):
        ordinal = self.market.ledger.max_offers - history.remaining + 1
        before = self.lanzen.state() if self.compact256 else None
        self.negotiation = Negotiation(
            self.market, view, request, policy,
            seed=_key(self.chance_seed, 17, view.context.turn_number, ordinal),
            clockwise_replies=self.public_counter_market,
        )
        if self.compact256:
            self.lanzen.negotiation_open(before, self.negotiation)

    def _post_direct_offer(self, view, policy, offer):
        if not self.public_counter_market:
            return super()._post_direct_offer(view, policy, offer)
        if not validate_trade_offer(offer, view, view.context):
            raise ValueError("invalid directed offer")
        history = self.market.history_for(self.env.observe())
        request = QuoteRequest((offer.recipient,), offer.give, offer.receive)
        self._open_negotiation(view, request, policy, history)
        return self.negotiation.quote.for_seat(offer.recipient)

    def step(self, action, *, context=None):
        before = self.lanzen.state() if self.lanzen is not None else None
        if self.negotiation is not None:
            group = self.negotiation
            if group.response_view.player_id == self.learner:
                self.trade_responses += 1
            observe_reply = self.lanzen.negotiation_reply if self.compact256 else None
            result = group.respond(action, observe_reply=observe_reply)
            if group.done:
                if group.quote.proposer == self.learner and group.paid is not None:
                    self.focal_offers_accepted += 1
                    self.last_focal_deal_turn = group.quote.turn
                self.negotiation = None
                if group.quote.quote_id == self._focal_offer_id:
                    self._focal_offer_id = None
                if self.compact256:
                    self.lanzen.negotiation_done(before, group)
            if result is not None:
                if before is not None and not self.compact256:
                    self.lanzen.deal(before, group.settlement)
                return result
            # A willingness or refusal has no native resource or reward transition.
            return StepResult(
                self.view, (0.0,) * 4, False, False, None, {"version": self.env.version}
            )

        # Match the studied dice and steal streams even when trading changes how
        # many ordinary actions precede a roll or an indexed steal.
        if action.kind == "ROLL" or (action.kind == "MOVE_ROBBER" and action.partner is not None):
            turn = self.view.context.turn_number
            if action.kind == "ROLL":
                seed = _key(self.chance_seed, 0, turn)
            else:
                seed = _key(self.chance_seed, 1, turn, self.steals[turn])
                self.steals[turn] += 1
            self.env._rng_state = random.Random(seed).getstate()
        purchase_turn = None
        if self.env.current_player == self.learner and action.kind in {
            "BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"
        }:
            ctx = context or self.view.context
            if ctx.kind == "PLAY_TURN" and ctx.has_rolled and not ctx.free_roads:
                purchase_turn = ctx.turn_number
        pending = self.env._pending if before is not None else None
        result = super().step(action, context=context)
        if before is not None:
            if pending is None:
                self.lanzen.ordinary_step(before, action)
            elif action.kind == "ACCEPT_TRADE":
                self.lanzen.deal(before, pending)
        if purchase_turn is not None:
            if action.kind == "BUILD_CITY" and self.first_focal_city_turn is None:
                self.first_focal_city_turn = purchase_turn
            if purchase_turn == self.last_focal_deal_turn:
                self.purchase_after_deal_turns.add(purchase_turn)
        return result

    def market_metrics(self):
        posted = [event.quote for event in self.market.history if event.kind == "posted"]
        own = [quote for quote in posted if quote.proposer == self.learner]
        settled = [
            event.quote
            for event in self.market.history
            if event.kind == "settled" and event.quote.proposer == self.learner
        ]
        deals = Counter(quote.turn for quote in settled)
        counters = {}
        if self.public_counter_market:
            sent = [event for event in self.market.history if event.kind == "countered"]
            taken = [event for event in self.market.history if event.kind == "counter_selected"]
            counters = {
                "market_rules": COUNTEROFFER_RULES,
                "public_counter_terms": True,
                "public_bank_and_discards": True,
                "clockwise_trade_replies": True,
                "focal_counters_sent": sum(e.seat == self.learner for e in sent),
                "focal_counters_received": sum(e.quote.proposer == self.learner for e in sent),
                "focal_counters_taken_as_owner": sum(e.seat == self.learner for e in taken),
                "focal_counters_taken_by_owner": sum(e.counter.proposer == self.learner for e in taken),
            }
        return {
            **counters,
            "focal_multi_recipient_offers": sum(len(quote.audience) > 1 for quote in own),
            "focal_broadcast_offers": sum(len(quote.audience) == 3 for quote in own),
            "focal_followup_offers": len(own) - len({quote.turn for quote in own}),
            "focal_multi_deal_turns": sum(count > 1 for count in deals.values()),
            "focal_deal_turns": len(deals),
            "focal_deal_turns_with_later_purchase": len(self.purchase_after_deal_turns),
            "focal_cards_paid": sum(sum(quote.give) for quote in settled),
            "focal_cards_acquired": sum(sum(quote.receive) for quote in settled),
            "first_focal_city_turn": self.first_focal_city_turn,
            "focal_quote_calls": len(self.focal_quote_seconds),
        }
