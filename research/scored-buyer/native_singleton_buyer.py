"""Compare the two live buyer choices in common, publicly supportable synthetic worlds."""

import hashlib
import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, replace
from time import perf_counter

from ..compact_native_trade import (
    CARDS,
    VALUE_GPTQ,
    VALUE_ONLY,
    NativeDeal,
    _public_packet,
    native_trade_identity,
    warm_native_trade,
)
from ..contracts import TradeOffer, resource_vector
from ..dynamic_trade_policy import DynamicTradePolicy
from .native_counter_market import market_record
from .native_counter_price import owner_payment, payable_deals, pricing_actor

TOLERANCE = 1e-6
DRAW_COUNT = 2
SERVICE_PIN = "16736c9773ba12d34f52e2d986d2748067ba56a1c7e79fd63ccf05df624a4615"
SERVICE_ID = {"manifest_sha256": SERVICE_PIN, "checkpoint_sha256": VALUE_ONLY[VALUE_GPTQ]}
RECEIPT_FIELD = "native_singleton_buyer"
_STATUSES = {
    "same_selection", "unsupported_menu", "unsupported_public_worlds",
    "model_unavailable", "kept_native", "selected_v11",
}
_VALUE_SERVICE_PID = None


def singleton_identity():
    identity = native_trade_identity(model_name=VALUE_GPTQ)
    if any(identity[field] != expected for field, expected in SERVICE_ID.items()):
        raise ValueError("installed singleton scoring service differs from the audited service")
    return identity


@dataclass(frozen=True)
class Review:
    selection: TradeOffer | None
    v11: TradeOffer | None
    status: str
    rows: int = 0
    owner_scores: tuple[tuple[float, ...], ...] = ()
    input_digests: tuple[str, ...] = ()


def choose_ranked(scores, native, v11):
    """Return V11 only if it clears every distinct alternative by the frozen margin."""
    expected = {None, native, v11}
    if native == v11 or scores.keys() != expected or not all(
        type(value) in {int, float} and math.isfinite(value) and 0 <= value <= 1
        for value in scores.values()
    ):
        return native
    if all(scores[v11] > scores[other] + TOLERANCE for other in expected - {v11}):
        return v11
    return native


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _wire_wallet(hand):
    _require(hand.keys() <= set(CARDS), "unknown resource in position")
    wallet = tuple(hand.get(card, 0) for card in CARDS)
    _require(all(type(n) is int and n >= 0 for n in wallet), "invalid resource wallet")
    return wallet


def _same_public_worlds(view, quote, willing, counters, packet):
    """Accept only complete posterior support and the same funded draw for every price."""
    owner = view.player_id
    beliefs = {belief.player_id: belief for belief in view.beliefs}
    players = sorted(view.players, key=lambda player: player.player_id)
    posterior = view.hand_posterior
    _require(
        beliefs.keys() == set(range(4))
        and [player.player_id for player in players] == list(range(4))
        and view.bank is not None
        and type(view.development_cards_remaining) is int
        and posterior is not None
        and sorted(posterior.player_ids) == list(range(4))
        and len(posterior.states) == len(posterior.weights) > 0
        and all(math.isfinite(w) and w >= 0 for w in posterior.weights),
        "missing or invalid public bank or actor posterior",
    )
    promises = dict.fromkeys(willing, quote.receive)
    promises.update((counter.proposer, counter.give) for counter in counters)
    lower = {
        seat: tuple(max(limit, promised) for limit, promised in zip(
            belief.lower, promises.get(seat, (0, 0, 0, 0, 0)), strict=True
        ))
        for seat, belief in beliefs.items()
    }
    lower[owner] = view.hand
    order = [posterior.player_ids.index(seat) for seat in range(4)]
    support = {
        tuple(state[i] for i in order)
        for state, weight in zip(posterior.states, posterior.weights, strict=True)
        if weight > 0
    }
    counts = [player.resource_count for player in players]
    supply = tuple(total - bank for total, bank in zip(
        view.rules.bank_resources, view.bank, strict=True
    ))
    _require(bool(support), "zero funded posterior support")
    for hands in support:
        _require(
            hands[owner] == view.hand
            and [sum(hand) for hand in hands] == counts
            and tuple(map(sum, zip(*hands, strict=True))) == supply
            and all(lo <= n <= hi for seat, hand in enumerate(hands)
                    for lo, n, hi in zip(lower[seat], hand, beliefs[seat].upper, strict=True)),
            "a public posterior world conflicts with holdings or observed funding",
        )

    deal_ids = list(range(len(packet["deals"])))
    for world in packet["worlds"]:
        state = world["state"]
        hands = tuple(_wire_wallet(player["hand"]) for player in state["players"])
        bank = {card: n for card, n in state["bank"].items() if card != "development"}
        _require(
            world["deals"] == deal_ids and hands in support
            and state["current"] == state["on_turn"] == owner
            and state["prompt"] == "main" and state["offer"] is None and state["free_roads"] == 0
            and [p["seat"] for p in state["players"]] == list(range(4))
            and [p["hand_size"] for p in state["players"]] == counts
            and _wire_wallet(bank) == view.bank
            and state["bank"]["development"] == view.development_cards_remaining,
            "sampled position is not a shared, funded public before-state",
        )


def _exact_transfer(state, deal):
    owner, seller, give, receive = deal
    players = list(state["players"])
    for seat, bill, proceeds in ((owner, give, receive), (seller, receive, give)):
        player = players[seat]
        hand = _wire_wallet(player["hand"])
        _require(all(a >= b for a, b in zip(hand, bill, strict=True)), "unfunded price")
        after = tuple(a - b + c for a, b, c in zip(hand, bill, proceeds, strict=True))
        players[seat] = {
            **player,
            "hand": {card: n for card, n in zip(CARDS, after, strict=True) if n},
            "hand_size": sum(after),
        }
    return {**state, "players": players}


def _probability(reply, owner):
    _require(
        reply.keys() == {"estimates", "native_rows", "probabilities"}
        and type(reply["native_rows"]) is int and reply["native_rows"] == 1
        and reply["estimates"] == [],
        "singleton response shape differs",
    )
    row = reply["probabilities"]
    _require(
        len(row) == 4 and all(type(p) in {int, float} and math.isfinite(p)
                              and 0 <= p <= 1.00001 for p in row)
        and abs(math.fsum(row) - 1) <= 1e-5,
        "invalid singleton probabilities",
    )
    return row[owner]


def _live_choice(selection, owner, prices):
    if selection is None:
        return True
    seller = selection.recipient if selection.proposer == owner else selection.proposer
    if selection.proposer == owner:
        return prices.get(seller) == selection
    return prices.get(seller) is selection


def review_menu(view, quote, willing, counters, native, ask, *, choose_v11=None):
    """Review one exact live menu before any cash moves, using only the owner's view."""
    v11 = None
    try:
        prices = payable_deals(view, quote, willing, counters)
        _require(
            _live_choice(native, view.player_id, prices)
            and any(price.proposer != view.player_id for price in prices.values()),
            "not a payable revised menu or native choice is unavailable",
        )
        choose_v11 = choose_v11 or pricing_actor().choose_deal
        v11 = choose_v11(view, quote, willing, counters)
        _require(_live_choice(v11, view.player_id, prices), "V11 choice is unavailable")
    except (ValueError, TypeError, AttributeError, LookupError, OSError):
        return Review(native, None, "unsupported_menu")
    if native == v11:
        return Review(native, v11, "same_selection")

    deals, choices = [], [None]
    try:
        for price in (native, v11):
            if price is None:
                continue
            payment = owner_payment(quote, price)
            deal = NativeDeal.from_offer(price, turn_owner=view.player_id)
            _require(
                (deal.proposer, deal.recipient, deal.give, deal.receive)
                == (payment.proposer, payment.recipient, payment.give, payment.receive),
                "price orientation differs from referee",
            )
            deals.append(deal)
            choices.append(price)
        packet, partial = _public_packet(view, deals, DRAW_COUNT)
        _require(
            packet is not None and not partial.roll_imputed and len(packet["worlds"]) == DRAW_COUNT
            and packet["deals"] == [[d.proposer, d.recipient, d.give, d.receive] for d in deals]
            and packet["legal"] == [["end_turn"]],
            "the fair sampler cannot provide exactly two common positions",
        )
        _same_public_worlds(view, quote, willing, counters, packet)
        # Validate every physical payment before making any inference requests.
        layouts = [
            [world["state"], *(_exact_transfer(world["state"], d) for d in packet["deals"])]
            for world in packet["worlds"]
        ]
    except (ValueError, TypeError, AttributeError, LookupError, OverflowError):
        return Review(native, v11, "unsupported_public_worlds")

    scores = {choice: [] for choice in choices}
    digests = []
    try:
        for layout in layouts:
            for choice, state in zip(choices, layout, strict=True):
                request = {**packet, "audit": True, "worlds": [{"state": state, "deals": []}]}
                body = json.dumps(request, sort_keys=True, separators=(",", ":"), allow_nan=False)
                scores[choice].append(_probability(ask(request), view.player_id))
                digests.append(hashlib.sha256(body.encode()).hexdigest())
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError, LookupError, EOFError):
        return Review(native, v11, "model_unavailable", len(digests), input_digests=tuple(digests))

    means = {choice: math.fsum(values) / DRAW_COUNT for choice, values in scores.items()}
    best = choose_ranked(means, native, v11)
    owner_scores = tuple(zip(*(scores[choice] for choice in choices), strict=True))
    return Review(best, v11, "selected_v11" if best == v11 else "kept_native",
                  len(digests), owner_scores, tuple(digests))


class NativeSingletonBuyer(DynamicTradePolicy):
    """Call the same native worker once; intervene only at its payable revised buyer menu."""

    def __init__(self, native, ask=None):
        super().__init__(native)
        native.native_counter_wire = []
        self._ask = ask
        self._acquisition = None
        self._open = None
        self._closed = []
        self._counts = Counter()
        self._service_failed = False

    def _score(self, request):
        global _VALUE_SERVICE_PID

        if self._service_failed:
            raise RuntimeError("singleton value service already failed this game")
        if self._ask is None:
            start = perf_counter()
            pid = os.getpid()
            try:
                self._ask = warm_native_trade(model_name=VALUE_GPTQ).ask
            finally:
                self._acquisition = {
                    "first_in_process": _VALUE_SERVICE_PID != pid,
                    "elapsed_ms": (perf_counter() - start) * 1000,
                }
            _VALUE_SERVICE_PID = pid
        return self._ask(request)

    def propose_quote(self, view, history):
        return self.stock.propose_quote(view, history)

    def choose_partner(self, view, quote, willing):
        return self.stock.choose_partner(view, quote, willing)

    def choose_deal(self, view, quote, willing, counters):
        if self._open is not None:
            raise ValueError("previous singleton buyer review has not closed")
        wires = self.stock.native_counter_wire
        before = len(wires)
        native = self.stock.choose_deal(view, quote, willing, counters)
        if not counters or len(wires) == before:
            return native

        start = perf_counter()
        wire = wires[-1]
        payable_counters = [
            counter.proposer for counter in counters
            if all(h >= n for h, n in zip(view.hand, counter.receive, strict=True))
        ]
        if not payable_counters:
            return native
        _require(
            len(wires) == before + 1 and wire == {
                "invitation": quote.quote_id, "turn": quote.turn, "version": quote.version,
                "owner": self.stock.seat, "legal_sellers": sorted((*willing, *payable_counters)),
                "partner": None if native is None else owner_payment(quote, native).recipient,
            },
            "the original native buyer choice differs from its exact menu",
        )
        env = self.stock.table.env
        try:
            owned = replace(view, hand_posterior=env.observer_hand_posterior(self.stock.seat))
        except (ValueError, RuntimeError, TypeError, AttributeError, LookupError):
            result = Review(native, None, "unsupported_menu")
        else:
            result = review_menu(owned, quote, willing, counters, native, self._score)
        if result.status == "model_unavailable":
            self._service_failed = True
        self._open = {
            **wire,
            "willing": list(willing),
            "payable_counters": payable_counters,
            "native": _payment_record(quote, native),
            "v11": _payment_record(quote, result.v11),
            "chosen": _payment_record(quote, result.selection),
            "status": result.status,
            "rows": result.rows,
            "owner_scores": [list(scores) for scores in result.owner_scores],
            "input_digests": list(result.input_digests),
            "service_acquisition": self._acquisition,
            "review_ms": (perf_counter() - start) * 1000,
        }
        self._acquisition = None
        self._counts[result.status] += 1
        return result.selection

    def observe_own_settlement(self, quote, payment):
        if self._open is None:
            return
        row = self._open
        _require(
            (row["invitation"], row["turn"], row["version"])
            == (quote.quote_id, quote.turn, quote.version)
            and row["chosen"] == _payment_record(quote, payment),
            "singleton buyer review differs from its factual referee closure",
        )
        self._closed.append(row)
        self._open = None

    def metrics(self, history):
        if self._open is not None:
            raise ValueError("singleton buyer review is missing its referee closure")
        market = market_record(history, self.stock.seat)
        eligible = {row["invitation"] for row in self._closed}
        witnessed = {(event.quote.quote_id, event.seat) for event in history
                     if event.quote.proposer == self.stock.seat and event.kind == "willing"}
        market["invitations"] = [item for item in market["invitations"] if item["invitation"] in eligible]
        for item in market["invitations"]:
            item["willing"] = [s for s in item["original"]["audience"]
                               if (item["invitation"], s) in witnessed]
        record = {
            "version": 1, "service": SERVICE_ID, "counts": dict(self._counts),
            "reviews": self._closed, "market": market,
        }
        verify_receipts(record)
        return record


def _payment_record(quote, selection):
    payment = owner_payment(quote, selection)
    if payment is None:
        return None
    return {
        "seller": payment.recipient,
        "offer_id": payment.offer_id,
        "give": list(payment.give),
        "receive": list(payment.receive),
    }


def _receipt_options(row):
    invitation, owner = row["invitation"], row["owner"]
    seats = row["legal_sellers"]
    _require(
        type(owner) is int and owner in range(4) and type(invitation) is str and bool(invitation)
        and len(seats) > 0 and sorted(set(seats)) == seats
        and all(type(seat) is int and seat in range(4) and seat != owner for seat in seats)
        and row["payable_counters"]
        and sorted((*row["willing"], *row["payable_counters"])) == seats,
        "malformed buyer wire identity",
    )
    options = {}
    for name in ("native", "v11", "chosen"):
        price = row[name]
        if price is None:
            options[name] = None
            continue
        _require(
            price["seller"] in seats
            and price["offer_id"] in {invitation, f"{invitation}-counter-{price['seller']}"},
            "buyer price is outside its wire menu",
        )
        options[name] = NativeDeal(owner, price["seller"], price["give"], price["receive"])
    expected_partner = None if options["native"] is None else options["native"].recipient
    _require(row["partner"] == expected_partner, "native price differs from the original wire choice")
    return options


def _verify_market(row, actual):
    # The market records when each reply arrived. The chooser sees prices in
    # the posted audience's order, which can differ from clockwise reply order.
    audience = actual["original"]["audience"]
    counter_sellers = {counter["seller"] for counter in actual["counters"]}
    payable = counter_sellers.intersection(row["payable_counters"])
    _require(
        all(row[key] == actual[key] for key in ("turn", "version", "owner", "willing"))
        and len(counter_sellers) == len(actual["counters"]) and counter_sellers <= set(audience)
        and [seat for seat in audience if seat in payable] == row["payable_counters"],
        "live prices differ from the recorded market invitation",
    )
    prices = {
        (seat, row["invitation"]): {
            "seller": seat, "offer_id": row["invitation"],
            "give": actual["original"]["give"], "receive": actual["original"]["receive"],
        }
        for seat in actual["willing"]
    }
    for counter in actual["counters"]:
        if counter["seller"] in row["payable_counters"]:
            price = {key: value for key, value in counter.items() if key != "revision"}
            price["offer_id"] = counter["revision"]
            prices[counter["seller"], counter["revision"]] = price
    for name in ("native", "v11", "chosen"):
        price = row[name]
        _require(price is None or price == prices.get((price["seller"], price["offer_id"])),
                 "a reviewed price differs from a posted market price")
    chosen = row["chosen"]
    if chosen is None:
        _require(actual["closing"] == "cancelled" and actual["closed_by"] == row["owner"]
                 and actual["payment"] is None, "withdrawal did not close unpaid")
    else:
        payment = {key: value for key, value in chosen.items() if key != "offer_id"}
        payment["id"] = chosen["offer_id"]
        _require(actual["closing"] == "settled" and actual["closed_by"] == chosen["seller"]
                 and actual["payment"] == payment, "reviewed price was not actually paid")


def verify_receipts(record):
    """Verify the model decision and exact typed closure against focal market events."""
    _require(
        record.keys() == {"version", "service", "counts", "reviews", "market"}
        and record["version"] == 1 and record["market"]["version"] == 1
        and record["service"] == SERVICE_ID,
        "invalid singleton buyer receipt header",
    )
    market = {item["invitation"]: item for item in record["market"]["invitations"]}
    _require(len(market) == len(record["market"]["invitations"]), "duplicate market receipt")
    statuses, seen = Counter(), set()
    observed_acquisition = False
    for row in record["reviews"]:
        status = row["status"]
        key = row["invitation"]
        _require(
            status in _STATUSES and key not in seen and type(row["rows"]) is int
            and type(row["turn"]) is int and row["turn"] >= 0
            and type(row["version"]) is int and row["version"] >= 0
            and type(row["review_ms"]) in {int, float}
            and math.isfinite(row["review_ms"]) and row["review_ms"] >= 0
            and len(row["input_digests"]) == row["rows"]
            and all(re.fullmatch("[0-9a-f]{64}", fp) for fp in row["input_digests"]),
            "malformed singleton review receipt",
        )
        options = _receipt_options(row)
        native, v11, chosen = (options[key] for key in ("native", "v11", "chosen"))
        _require(
            row["chosen"] == row["v11" if status == "selected_v11" else "native"],
            "review result chose an unrelated price",
        )
        rows = DRAW_COUNT * len({None, native, v11})
        acquisition = row["service_acquisition"]
        if acquisition is not None:
            _require(
                not observed_acquisition and status in {"selected_v11", "kept_native", "model_unavailable"}
                and type(acquisition["first_in_process"]) is bool
                and type(acquisition["elapsed_ms"]) in {int, float}
                and 0 <= acquisition["elapsed_ms"] <= row["review_ms"],
                "invalid or repeated singleton value service acquisition",
            )
            observed_acquisition = True
        if status in {"selected_v11", "kept_native", "model_unavailable"}:
            _require(native != v11 and (0 <= row["rows"] < rows if status == "model_unavailable"
                                        else row["rows"] == rows), "review row count differs")
            _require(chosen == (v11 if status == "selected_v11" else native), "wrong selected price")
        if status in {"selected_v11", "kept_native"}:
            ordered = [None, *(option for option in (native, v11) if option is not None)]
            points = row["owner_scores"]
            _require(
                len(points) == DRAW_COUNT and all(len(draw) == len(ordered) for draw in points)
                and all(type(value) in {float, int} and math.isfinite(value) and 0 <= value <= 1.00001
                        for draw in points for value in draw),
                "owner score coordinates differ from reviewed prices",
            )
            means = {option: math.fsum(values) / DRAW_COUNT
                     for option, values in zip(ordered, zip(*points, strict=True), strict=True)}
            _require(chosen == choose_ranked(means, native, v11), "receipt does not follow score margin")
        else:
            _require(row["owner_scores"] == [], "incomplete review archived owner scores")
            if status != "model_unavailable":
                _require(row["rows"] == 0, "unsupported review has value rows")
            if status == "same_selection":
                _require(row["native"] == row["v11"], "V11 did not agree with the native price")
        _verify_market(row, market[key])
        seen.add(key)
        statuses[status] += 1
    _require(statuses == record["counts"] and seen == market.keys(),
             "singleton review tally differs from receipts")


def verify_game_receipts(row):
    """Reconcile the local market receipt with the production focal cash and counter logs."""
    record = row[RECEIPT_FIELD]
    verify_receipts(record)
    owner = row["seat"]
    focal_prices = [entry for entry in row["counter_deals"] if entry["owner"] == owner]
    _require(
        all(isinstance(entry.get(key), (tuple, list)) for entry in focal_prices
            for key in ("owner_gave", "owner_received")),
        "counter cash lacks typed resource baskets",
    )
    # The referee emits tuples. Reading the same game from JSON yields lists.
    revisions = {
        entry["invitation"]: {
            **entry,
            "owner_gave": resource_vector(entry["owner_gave"]),
            "owner_received": resource_vector(entry["owner_received"]),
        }
        for entry in focal_prices
    }
    cash = Counter((deal["turn"], deal["other"], deal["paid"], deal["received"])
                   for deal in row["leader_exposure"]["deals"] if deal["role"] == "outgoing")
    _require(
        len(revisions) == len(focal_prices) == row["focal_counters_taken_as_owner"]
        and sum(cards * n for (_, _, cards, _), n in cash.items()) == row["focal_cards_paid"]
        and sum(cards * n for (_, _, _, cards), n in cash.items()) == row["focal_cards_acquired"],
        "focal cash or revised counter population differs",
    )
    reviewed_cash = Counter()
    reviewed_revisions = set()
    for review in record["reviews"]:
        price = review["chosen"]
        invitation = review["invitation"]
        turn = review["turn"]
        _require(review["owner"] == owner, "receipt belongs to another focal seat")
        if price is None or price["offer_id"] == invitation:
            _require(invitation not in revisions, "unexpected counter payment on pass or original")
        else:
            _require(revisions.get(invitation) == {
                "turn": turn, "invitation": invitation, "owner": owner,
                "counter_author": price["seller"], "owner_gave": resource_vector(price["give"]),
                "owner_received": resource_vector(price["receive"]),
            }, "counter cash differs from the reviewed price")
            reviewed_revisions.add(invitation)
        if price is not None:
            reviewed_cash[turn, price["seller"], sum(price["give"]), sum(price["receive"])] += 1
    _require(reviewed_revisions == revisions.keys() and not reviewed_cash - cash,
             "reviewed payments and independent focal cash differ")
    return record["counts"]
