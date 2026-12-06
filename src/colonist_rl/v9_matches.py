"""Play the promoted V9 policy through the shared simulator evaluation loop."""

import random
import time
from collections import Counter

from .adapters.lanzenbrecher import LanzenTable
from .contracts import Action
from .dynamic_market import Market
from .dynamic_play import Negotiation
from .dynamic_trade_policy import DynamicTradePolicy
from .race_action_effects import _key
from .simulator import StepResult
from .training import _expired, _MatchDriver


class V9MatchDriver(_MatchDriver):
    """Present each invited seat with its own legal reply, including the focal seat."""

    def __init__(self, env, learner, seed, *args, public_market_actor=None, **kwargs):
        self.lanzen = None
        self.public_market_actor = public_market_actor
        self.lanzen_seed = seed * 4 + learner
        try:
            super().__init__(env, learner, seed, *args, **kwargs)
        except BaseException:
            self.close()
            raise
        self.market = Market(env)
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

    def close(self, winner=None):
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
        ordinal = self.market.ledger.max_offers - history.remaining + 1
        self.negotiation = Negotiation(
            self.market,
            view,
            request,
            policy,
            seed=_key(self.chance_seed, 17, ctx.turn_number, ordinal),
        )
        self.offers += 1
        self.focal_offers += actor == self.learner

    def step(self, action, *, context=None):
        before = self.lanzen.state() if self.lanzen is not None else None
        if self.negotiation is not None:
            group = self.negotiation
            if group.response_view.player_id == self.learner:
                self.trade_responses += 1
            result = group.respond(action)
            if group.done:
                if group.quote.proposer == self.learner and group.paid is not None:
                    self.focal_offers_accepted += 1
                    self.last_focal_deal_turn = group.quote.turn
                self.negotiation = None
            if result is not None:
                if before is not None:
                    self.lanzen.deal(before, group.quote.for_seat(group.paid))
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
        return {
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
