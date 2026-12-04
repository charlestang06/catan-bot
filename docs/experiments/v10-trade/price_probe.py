"""Cross city shortfalls, budgets and sellers' reservation prices on identical positions."""

import csv
import itertools
import sys

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    TradeOffer,
)
from colonist_rl.dynamic_market import TurnLedger
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.negotiated_pricing import NegotiatedPricePolicy
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.v10_trade import V10TradePolicy

EMPTY = (0, 0, 0, 0, 0)
CITY = (0, 0, 0, 2, 3)


def view_for(hands, version):
    players = tuple(
        PublicPlayer(i, 3, sum(h), 0, roads_left=0, settlements_left=0, cities_left=3)
        for i, h in enumerate(hands)
    )
    return Observation(
        0,
        BoardSpec.standard(7),
        RulesConfig.standard(),
        DecisionContext(
            "PLAY_TURN",
            0,
            0,
            version=version,
            turn_number=24,
            has_rolled=True,
            eligible_partners=(1, 2, 3),
        ),
        players,
        hands[0],
        EMPTY,
        (Building(0, 0),),
        (),
        0,
        (Action("END_TURN"),),
        tuple(ResourceBelief(i, h, h, h, EMPTY, True) for i, h in enumerate(hands) if i),
        development_cards_remaining=0,
    )


def run(policy_type, missing, spare, supply, prices):
    policy = policy_type(DiscardValuePolicy())
    hands = [(spare[0], spare[1], 0, 2, 3 - missing), *((0, 0, 0, 0, n) for n in supply)]
    ledger, paid, requests, trades = TurnLedger(), 0, 0, 0
    for _ in range(3):
        view = view_for(hands, trades)
        history = ledger.history_for(view)
        assert history.remaining == 3 - requests
        request = policy.propose_quote(view, history)
        if request is None:
            break
        requests += 1
        token = ledger.submitted(view, request)
        willing = []
        for seat in request.audience:
            affordable = all(h >= c for h, c in zip(hands[seat], request.receive))
            fair = sum(request.give) >= prices[seat - 1] * sum(request.receive)
            if affordable and fair:
                willing.append(seat)
            else:
                ledger.decline(token, seat, request.give, request.receive)
        if willing:
            partner = willing[0]
            term = TradeOffer(str(requests), 0, partner, request.give, request.receive)
            ledger.settle(token, term)
            delta = tuple(r - g for r, g in zip(request.receive, request.give))
            hands[0] = tuple(n + d for n, d in zip(hands[0], delta))
            hands[partner] = tuple(n - d for n, d in zip(hands[partner], delta))
            trades += 1
            paid += sum(request.give)
            if all(h >= c for h, c in zip(hands[0], CITY)):
                return 1, paid, requests, 0
    return 0, paid, requests, int(bool(trades))


def main():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "arm",
            "missing_ore",
            "spare_wood",
            "spare_brick",
            "ore_by_seller",
            "reservation_prices",
            "funded",
            "cards_paid",
            "requests",
            "stranded",
        )
    )
    for missing, spare, supply, prices in itertools.product(
        (1, 2),
        ((1, 1), (1, 2), (2, 1)),
        ((2, 0, 0), (1, 1, 0), (2, 1, 1)),
        ((1, 1, 1), (2, 1, 1), (2, 2, 2)),
    ):
        for name, arm in (
            ("direct", DynamicTradePolicy),
            ("cheap-first", NegotiatedPricePolicy),
            ("contingent", V10TradePolicy),
        ):
            writer.writerow(
                (
                    name,
                    missing,
                    *spare,
                    "/".join(map(str, supply)),
                    "/".join(map(str, prices)),
                    *run(arm, missing, spare, supply, prices),
                )
            )


if __name__ == "__main__":
    main()
