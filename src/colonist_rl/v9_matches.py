"""Play the promoted V9 policy through the shared simulator evaluation loop."""

import random
from collections import Counter

from .contracts import Action
from .dynamic_market import Market
from .dynamic_play import Negotiation
from .dynamic_trade_policy import DynamicTradePolicy
from .race_action_effects import _key
from .simulator import StepResult
from .training import _expired, _MatchDriver


class V9MatchDriver(_MatchDriver):
    """Present each invited seat with its own legal reply, including the focal seat."""

    def __init__(self, env, learner, seed, *args, **kwargs):
        super().__init__(env, learner, seed, *args, **kwargs)
        self.market = Market(env)
        self.negotiation = None
        self.chance_seed = seed * 4 + learner
        deck = env.game.state.development_listdeck
        deck.sort()
        random.Random(_key(self.chance_seed, 2)).shuffle(deck)
        self.steals = Counter()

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
        if not isinstance(policy, DynamicTradePolicy):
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
        if self.negotiation is not None:
            group = self.negotiation
            if group.response_view.player_id == self.learner:
                self.trade_responses += 1
            result = group.respond(action)
            if group.done:
                if group.quote.proposer == self.learner and group.paid is not None:
                    self.focal_offers_accepted += 1
                self.negotiation = None
            if result is not None:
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
        return super().step(action, context=context)

    def market_metrics(self):
        posted = [event.quote for event in self.market.history if event.kind == "posted"]
        own = [quote for quote in posted if quote.proposer == self.learner]
        deals = Counter(
            event.quote.turn
            for event in self.market.history
            if event.kind == "settled" and event.quote.proposer == self.learner
        )
        return {
            "focal_multi_recipient_offers": sum(len(quote.audience) > 1 for quote in own),
            "focal_broadcast_offers": sum(len(quote.audience) == 3 for quote in own),
            "focal_followup_offers": len(own) - len({quote.turn for quote in own}),
            "focal_multi_deal_turns": sum(count > 1 for count in deals.values()),
        }
