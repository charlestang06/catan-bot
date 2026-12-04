"""Deliver one dynamic invitation through the participating players' ordinary decisions."""

import random
from collections import Counter

import torch

from .contracts import Action, Observation
from .dynamic_market import Market, QuoteRequest
from .dynamic_trade_policy import DynamicTradePolicy
from .e2e_game import EndToEndGame
from .planner.human_opponent import HumanTournamentPolicy
from .planner.policy import V9PlannerBase
from .planner.v9 import V9Policy
from .planner.v9_presets import (
    DYNAMIC_V9_BASES,
    HAND_FORECAST_PRESETS,
    v9_market_type,
    v9_policy_type,
)
from .race_action_effects import _key

OPPONENT_FIELDS = {
    "dynamic": ("dynamic",) * 3,
    "v9": ("stock",) * 3,
    "tournament": ("tournament",) * 3,
    "mixed": ("stock", "strict", "permissive"),
}
_PURCHASES = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}


def dynamic_v9_player(name="v9") -> DynamicTradePolicy:
    """Use the selected V9 decisions for moves and replies, with dynamic outgoing quotes."""
    stock = v9_policy_type(DYNAMIC_V9_BASES[name])()
    return v9_market_type(name)(stock)


def dynamic_v9_identity(name):
    player = dynamic_v9_player(name)
    return f"{player.stock.identity}+{player.trade_identity}"


V9_IDENTITY = dynamic_v9_identity("v9")


class Negotiation:
    """Present each response to its actual seat, then settle at most one exchange."""

    def __init__(
        self,
        market: Market,
        view: Observation,
        request: QuoteRequest,
        policy: DynamicTradePolicy,
        *,
        seed: int,
    ):
        self.market = market
        self.owner_view = view
        self.policy = policy
        self.quote = market.post(
            view.player_id, view.context.version, request.audience, request.give, request.receive
        )
        self._order = list(self.quote.audience)
        random.Random(seed).shuffle(self._order)
        self.replies: list[tuple[int, bool]] = []
        self.paid: int | None = None

    @property
    def done(self) -> bool:
        return self.market.active is not self.quote

    @property
    def response_view(self) -> Observation:
        if self.done:
            raise ValueError("negotiation has ended")
        return self.market.response_view(self.quote, self._order[len(self.replies)])

    def respond(self, action: Action):
        """Consume a legal reply. Return a simulator transition only when cards move."""
        if self.done:
            raise ValueError("negotiation has ended")
        seat = self._order[len(self.replies)]
        result = self.market.respond(self.quote, seat, action)
        self.replies.append((seat, action.kind == "ACCEPT_TRADE"))
        if result is not None:
            self.paid = seat
        elif not self.done and len(self.replies) == len(self._order):
            partner = self.policy.choose_partner(
                self.owner_view, self.quote, self.market.willing(self.quote)
            )
            if partner is None:
                self.market.withdraw(self.quote, self.quote.proposer)
            else:
                result = self.market.select(self.quote, self.quote.proposer, partner)
                self.paid = partner
        observer = getattr(self.policy, "observe_quote_receipt", None)
        if observer is not None:
            if action.kind == "REJECT_TRADE":
                observer(self.quote, seat, settled=False)
            if self.paid is not None:
                observer(self.quote, self.paid, settled=True)
        return result


def _player(role):
    if role == "dynamic":
        return dynamic_v9_player()
    if role in DYNAMIC_V9_BASES:
        return dynamic_v9_player(role)
    if role == "stock":
        return V9Policy()
    if role == "tournament":
        return HumanTournamentPolicy(return_survival=True)
    if role in ("strict", "permissive"):
        return V9PlannerBase(exact_trades=role == "strict")
    raise ValueError(f"unknown market opponent {role!r}")


def _can_shop(view):
    ctx = view.context
    return (
        ctx.kind == "PLAY_TURN"
        and ctx.actor == ctx.turn_owner == view.player_id
        and ctx.has_rolled
        and not ctx.free_roads
        and not ctx.discard_remaining
        and ctx.offer is None
        and bool(ctx.eligible_partners)
        and any(view.hand)
        and Action("END_TURN") in view.legal_actions
    )


@torch.inference_mode()
def play_market_game(
    board_seed: int,
    *,
    roster=("dynamic",) * 4,
    profile="proposer_selects",
    chance_seed=None,
    max_steps=4000,
):
    """Play the four-seat market game with the study's matched board, dice, deck and steals."""
    if len(roster) != 4:
        raise ValueError("market games require four seats")
    # Historical manifests used "v10" for the bounded-hand, scalar trader.
    roster = tuple("v10-stock-hands" if role == "v10" else role for role in roster)
    if HAND_FORECAST_PRESETS.intersection(roster):
        raise ValueError(
            "This historical runner cannot supply live hand posteriors. Use "
            "python -m colonist_rl.v9_research with a forecast player in its manifest."
        )
    players = [_player(role) for role in roster]
    chance_seed = board_seed * 4 if chance_seed is None else chance_seed
    game = EndToEndGame(board_seed, chance_seed=chance_seed, max_steps=max_steps, trading=False)
    market = Market(game._env, profile=profile, max_offers=3)
    stats = [Counter() for _ in players]
    turn_requests = Counter()
    turn_deals = Counter()
    last_deal = None
    while not game.done:
        view, _ = game.decision()
        seat, turn = view.player_id, view.context.turn_number
        player = players[seat]
        dynamic = isinstance(player, DynamicTradePolicy)
        quote = None
        if (
            game.steps < max_steps - 1
            and turn_requests[turn] < (3 if dynamic else 1)
            and _can_shop(view)
        ):
            quote = (
                player.propose_quote(view, market.history_for(view))
                if dynamic
                else player.propose(view)
            )
        if quote is None:
            move = player.act(view)
            if move.kind in _PURCHASES and last_deal == (turn, seat):
                stats[seat]["purchases_after_deal"] += 1
            last_deal = None
            game.step(view.legal_actions.index(move))
            continue

        turn_requests[turn] += 1
        stats[seat]["offers"] += 1
        stats[seat]["followups"] += turn_requests[turn] > 1
        if dynamic:
            stats[seat]["multi_recipient"] += len(quote.audience) > 1
            negotiation = Negotiation(
                market, view, quote, player, seed=_key(chance_seed, 17, turn, turn_requests[turn])
            )
            while not negotiation.done:
                reply_view = negotiation.response_view
                result = negotiation.respond(players[reply_view.player_id].act(reply_view))
            paid = negotiation.paid
        else:
            reply_view = game._env.offer_trade(quote)
            reply = players[reply_view.player_id].act(reply_view)
            result = game._env.step(reply)
            paid = quote.recipient if reply.kind == "ACCEPT_TRADE" else None
        if result is not None:
            game._view = result.observation
            game.winner = result.winner
            game.truncated = result.truncated
        if paid is not None:
            turn_deals[turn] += 1
            stats[seat]["deals"] += 1
            stats[seat]["multi_deal_turns"] += turn_deals[turn] == 2
            last_deal = (turn, seat)

    game._env.assert_resource_conservation()
    return {
        "winner": game.winner,
        "censored": game.truncated,
        "points": list(game.points),
        "turns": game.turns,
        "versions": game.steps,
        "seats": [dict(counts) for counts in stats],
    }
