"""Four-seat Catan with one actor-visible action menu and matched chance streams."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from dataclasses import asdict, replace
from functools import lru_cache
from itertools import combinations_with_replacement

from .contracts import RESOURCES, Observation, TradeOffer
from .race_action_effects import _key
from .simulator import corrected_game

_CARDS = tuple(tuple(int(i == j) for j in range(5)) for i in range(len(RESOURCES)))
_PRICES = _CARDS + tuple(
    tuple(a + b for a, b in zip(left, right, strict=True))
    for left, right in combinations_with_replacement(_CARDS, 2)
)


@lru_cache(maxsize=243)  # 0, 1 or 2+ held for each of the five resources
def _terms(hand):
    return tuple(
        (price, card)
        for price in _PRICES
        if all(cost <= n for cost, n in zip(price, hand, strict=True))
        for i, card in enumerate(_CARDS)
        if not price[i]
    )


def legal_offers(view: Observation) -> tuple[TradeOffer, ...]:
    """All directed offers paying one or two cards for one different resource.

    Only the acting player's hand restricts prices. Recipients decide which
    offers they can fund using their own observation on the response step.
    """
    ctx = view.context
    if not (
        ctx.kind == "PLAY_TURN"
        and ctx.actor == ctx.turn_owner == view.player_id
        and ctx.has_rolled
        and not ctx.free_roads
        and not ctx.discard_remaining
        and ctx.offer is None
        and any(a.kind == "END_TURN" for a in view.legal_actions)
    ):
        return ()
    terms = _terms(tuple(min(n, 2) for n in view.hand))
    offer_id = f"e2e-{ctx.version}-{ctx.actor}"
    return tuple(
        TradeOffer(offer_id, ctx.actor, recipient, give, receive)
        for recipient in sorted(ctx.eligible_partners, key=lambda seat: (seat - ctx.actor) % 4)
        for give, receive in terms
    )


class EndToEndGame:
    """Apply ordinary actions and domestic proposals through the same integer menu.

    One proposal may be submitted per turn. Before submission, acting normally
    preserves the opportunity to offer later that turn. All seats use the same
    budget, including stock opponents. A cap censors the outcome.
    """

    def __init__(self, board_seed: int, *, chance_seed=None, max_steps=4000, trading=True):
        if type(max_steps) is not int or max_steps <= 0:
            raise ValueError("max_steps must be a positive integer")
        if type(trading) is not bool:
            raise ValueError("trading must be a bool")
        self._env = corrected_game(max_steps=max_steps, cache_observations=True)
        self._view = self._env.reset(board_seed)
        self._chance_seed = board_seed if chance_seed is None else chance_seed
        deck = self._env.game.state.development_listdeck
        deck.sort()
        random.Random(_key(self._chance_seed, 2)).shuffle(deck)
        self._steals = Counter()
        self._max_steps = max_steps
        self._trading = trading
        self._last_offer_turn = None
        self._offers = None
        self._stock_proposal: tuple[int, TradeOffer] | None = None
        self.rolls: list[tuple[int, int]] = []
        self.offer_count = 0
        self.accept_count = 0
        self.winner: int | None = None
        self.truncated = False

    @property
    def steps(self):
        return self._view.context.version

    @property
    def turns(self):
        return self._view.context.turn_number

    @property
    def done(self):
        return self.truncated or self.winner is not None

    @property
    def points(self):
        """Absolute-seat scores for a finished or censored match report."""
        if not self.done:
            raise ValueError("final points are available when the game ends")
        return self._env._actual_vp()

    def decision(self) -> tuple[Observation, tuple[TradeOffer, ...]]:
        if self.done:
            raise ValueError("game has ended")
        if self._offers is None:
            enabled = self._trading and self.turns != self._last_offer_turn
            self._offers = legal_offers(self._view) if enabled else ()
        return self._view, self._offers

    def initial_fingerprints(self):
        """Audit the initialized board and deck without exposing them to an acting policy."""
        if self.steps != 0:
            raise ValueError("capture the initial conditions before the first action")
        state = {
            "initial_board_sha256": asdict(self._view.board),
            "initial_deck_sha256": self._env.game.state.development_listdeck,
        }
        return {
            field: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
            for field, value in state.items()
        }

    def stock_index(self, policy) -> int:
        """Run one supplied stock seat, preserving its original proposal and action choice."""
        view, offers = self.decision()
        self._stock_proposal = None
        if offers:
            proposed = policy.propose(view)
            if proposed is not None:
                for i, offer in enumerate(offers, len(view.legal_actions)):
                    if (
                        proposed.proposer == offer.proposer
                        and proposed.recipient == offer.recipient
                        and proposed.give == offer.give
                        and proposed.receive == offer.receive
                    ):
                        # Opponent policies can use the full response observation,
                        # including the source policy's opaque transaction ID.
                        self._stock_proposal = (i, replace(offer, offer_id=proposed.offer_id))
                        return i
                raise ValueError(f"stock proposal outside the agreed menu: {proposed}")
        return view.legal_actions.index(policy.act(view))

    def step(self, index: int) -> None:
        view, offers = self.decision()
        n = len(view.legal_actions)
        if type(index) is not int or not 0 <= index < n + len(offers):
            raise ValueError("action index outside the current menu")
        turn = self.turns
        if index >= n:
            chosen = offers[index - n]
            if self._stock_proposal is not None and self._stock_proposal[0] == index:
                chosen = self._stock_proposal[1]
            self._view = self._env.offer_trade(chosen)
            self._last_offer_turn = turn
            self.offer_count += 1
        else:
            action = view.legal_actions[index]
            # Couple rolls by public turn, steals by ordinal within turn and
            # development cards by deck position, even after policies diverge.
            if action.kind == "ROLL":
                self._env._rng_state = random.Random(_key(self._chance_seed, 0, turn)).getstate()
            elif action.kind == "MOVE_ROBBER" and action.partner is not None:
                steal = self._steals[turn]
                self._steals[turn] += 1
                self._env._rng_state = random.Random(
                    _key(self._chance_seed, 1, turn, steal)
                ).getstate()
            result = self._env.step(action)
            self._view = result.observation
            self.winner = result.winner
            if action.kind == "ROLL":
                roll = next(e for e in reversed(self._view.events) if e.kind == "DICE_ROLL")
                self.rolls.append((turn, roll.count))
            self.accept_count += int(action.kind == "ACCEPT_TRADE")
        self.truncated = self.winner is None and self.steps >= self._max_steps
        self._offers = None
        self._stock_proposal = None
