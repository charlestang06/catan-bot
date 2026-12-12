"""A policy worker for one seat attached to a first-party game referee."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from importlib import import_module
from typing import Protocol

from ...contracts import Action, Observation, TradeOffer, resource_vector
from ...dynamic_market import Quote, QuoteRequest, TurnHistory
from ...dynamic_play import dynamic_v9_player
from ...trades import validate_trade_offer
from ..errors import PerceptionError
from ..observation_io import _envelope, _integer, view_from_dict
from .decision import select_action

FORMAT = "catan-bot.colonist-seat"
SEAT_POLICIES = ("v8", "v9", "v9-direct-price", "v9-negotiated", "v10")


class SeatPolicy(Protocol):
    """The required move interface. Trading hooks are optional."""

    def act(self, view: Observation) -> Action: ...


def move_request(observation: dict, decision_id: int) -> dict:
    return {
        "format": FORMAT,
        "version": 1,
        "decision_id": decision_id,
        "observation": observation,
        "op": "move",
    }


@contextmanager
def seat_policy_factory(policy: str, model_factory: str | None = None):
    """Load the policy once, then create one policy instance per seat."""
    if model_factory is not None:
        module, sep, name = model_factory.partition(":")
        if not sep or not module or not name:
            raise ValueError("model factory must be an importable module:callable")
        factory = getattr(import_module(module), name)
        if not callable(factory):
            raise ValueError("model factory is not callable")
        yield factory
    elif policy in ("v13", "v13.1"):
        from .v13_live import v13_live_policy

        with v13_live_policy(policy) as create:
            yield create
    elif policy == "v10":
        from .v10_release import v10_seat_policy

        with v10_seat_policy() as create_policy:
            yield lambda _seat: create_policy()
    elif policy == "v8":
        from ...planner.policy import PlannerPolicy

        yield lambda _seat: PlannerPolicy()
    elif policy in SEAT_POLICIES:
        yield lambda _seat: dynamic_v9_player(policy)
    else:
        raise ValueError(f"unknown public-view policy {policy!r}")


def _valid_quote(view: Observation, quote: Quote) -> bool:
    audience = quote.audience
    return (
        bool(audience)
        and all(_integer(seat) for seat in audience)
        and len(set(audience)) == len(audience)
        and all(validate_trade_offer(quote.for_seat(seat), view, view.context) for seat in audience)
    )


def _prices(rows):
    return frozenset(
        (seat, resource_vector(give), resource_vector(receive)) for seat, give, receive in rows
    )


class BotSeat:
    """Choose actions without owning the board, turn clock, or resource ledger."""

    def __init__(self, seat: int, policy: SeatPolicy):
        if not _integer(seat):
            raise ValueError("seat must be a nonnegative integer")
        if not callable(getattr(policy, "act", None)):
            raise TypeError("a seat policy must implement act(observation)")
        self.seat = seat
        self.policy = policy
        self._last_id = -1
        self._last_version = -1
        self._last_request = None
        self._last_reply = None

    def handle(self, request: dict) -> dict:
        """Handle a referee decision. An exact retry reuses the same choice."""
        _envelope(request, FORMAT)
        decision_id = request.get("decision_id")
        if not _integer(decision_id) or decision_id < self._last_id:
            raise PerceptionError("decision_id must be a nondecreasing nonnegative integer")
        serialized = json.dumps(request, sort_keys=True, allow_nan=False)
        if decision_id == self._last_id:
            if serialized != self._last_request:
                raise PerceptionError("decision_id was reused for a different request")
            return deepcopy(self._last_reply)

        view = view_from_dict(request["observation"])
        context = view.context
        if (
            type(view.player_id) is not int
            or type(context.actor) is not int
            or view.player_id != self.seat
            or context.actor != self.seat
            or not view.legal_actions
        ):
            raise PerceptionError("decision must belong to this bot seat")
        if context.version < self._last_version:
            raise PerceptionError("the referee sent an obsolete position")

        operation = request.get("op")
        if operation == "move":
            action = select_action(view, self.policy.act)
            choice = {"action_index": view.legal_actions.index(action)}
        elif operation == "quote":
            choice = {"proposal": self._propose(view, request["history"])}
        elif operation == "finalize":
            quote = Quote(**request["quote"])
            choice = {"partner": self._pick_partner(view, quote, request["willing"])}
        else:
            raise PerceptionError("expected a move, quote, or finalize request")

        reply = {
            "format": FORMAT,
            "version": 1,
            "decision_id": decision_id,
            "observation_version": context.version,
            "seat": self.seat,
            "op": operation,
            **choice,
        }
        self._last_id = decision_id
        self._last_version = context.version
        self._last_request = serialized
        self._last_reply = reply
        return deepcopy(reply)

    def _propose(self, view: Observation, evidence: dict) -> dict | None:
        remaining = evidence["remaining"]
        if not _integer(remaining):
            raise PerceptionError("remaining quote budget must be a nonnegative integer")
        history = TurnHistory(
            remaining,
            declined=_prices(evidence.get("declined", ())),
            settled=tuple(TradeOffer(**offer) for offer in evidence.get("settled", ())),
            attempted=_prices(evidence.get("attempted", ())),
        )
        propose = getattr(self.policy, "propose_quote", None)
        terms = propose(view, history) if callable(propose) else None
        if terms is None:
            return None
        context = view.context
        if not isinstance(terms, QuoteRequest) or history.remaining == 0:
            raise PerceptionError("policy returned an invalid proposal")
        quote = Quote(
            "proposed",
            context.version,
            context.turn_number,
            view.player_id,
            terms.audience,
            terms.give,
            terms.receive,
        )
        if not _valid_quote(view, quote):
            raise PerceptionError("proposed trade is outside the current market")
        return asdict(terms)

    def _pick_partner(self, view: Observation, quote: Quote, willing: list[int]) -> int | None:
        context = view.context
        if (
            not _integer(quote.version)
            or quote.version != context.version
            or not _integer(quote.turn)
            or quote.turn != context.turn_number
            or not _valid_quote(view, quote)
        ):
            raise PerceptionError("trade selection requires a current offer from this seat")
        if not isinstance(willing, list) or any(
            not _integer(seat) or seat not in quote.audience for seat in willing
        ):
            raise PerceptionError("willing seats must have been invited to the offer")
        choose = getattr(self.policy, "choose_partner", None)
        partner = choose(view, quote, willing) if callable(choose) else None
        if partner is not None and (not _integer(partner) or partner not in willing):
            raise PerceptionError("policy selected a partner who has not accepted the offer")
        return partner


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run one referee-connected Catan bot seat")
    parser.add_argument("--seat", type=int, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--policy", choices=SEAT_POLICIES, default="v9")
    source.add_argument("--model-factory", help="importable module:callable accepting the seat ID")
    args = parser.parse_args(argv)
    try:
        with seat_policy_factory(args.policy, args.model_factory) as create_policy:
            worker = BotSeat(args.seat, create_policy(args.seat))
            for line in sys.stdin:
                if line.strip():
                    reply = worker.handle(json.loads(line))
                    print(json.dumps(reply, allow_nan=False), flush=True)
    except (
        AttributeError,
        ImportError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ) as error:
        print(f"Colonist seat error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
