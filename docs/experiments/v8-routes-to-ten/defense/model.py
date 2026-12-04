"""Compare full-table finish probabilities under the same sampled public worlds."""

from collections import Counter
from dataclasses import replace
from random import Random

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import DEVELOPMENT_CARDS
from colonist_rl.incoming_trade_risk import point_build_options, possible_trade_hands
from colonist_rl.planner.opening_portfolios import _port_ratios
from colonist_rl.public_round_forecast import _public_roll_demands
from colonist_rl.trades import validate_trade_offer

N = 24
ARMS = ("ports", "cards")
CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
SITE = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
ZERO = (0,) * 5


def identity(x):
    if x is None:
        return None
    if hasattr(x, "kind"):
        return {"kind": x.kind, "partner": x.partner, "target": x.target}
    return {"partner": x.recipient, "give": x.give, "receive": x.receive}


def options(view, parent, kind):
    if kind == "robber":
        return [a for a in view.legal_actions if a.kind == "MOVE_ROBBER"]
    if kind == "incoming":
        return list(view.legal_actions)
    result = [parent, None]
    for seat in view.context.eligible_partners:
        if seat != parent.recipient:
            alt = replace(parent, recipient=seat)
            if validate_trade_offer(alt, view, view.context):
                result.append(alt)
    return result


def resource_worlds(view, rng):
    choices = {}
    for p in view.players:
        seat = p.player_id
        if seat == view.player_id:
            continue
        offer = view.context.offer
        required = offer.give if offer and offer.proposer == seat else ZERO
        choices[seat] = possible_trade_hands(view, seat, required)
        if not choices[seat]:
            return None
    hands = []
    for _ in range(16 * N):
        sample = [view.hand if s == view.player_id else rng.choice(choices[s]) for s in range(4)]
        if all(
            sum(c) <= n
            for c, n in zip(zip(*sample, strict=True), view.rules.bank_resources, strict=True)
        ):
            hands.append(sample)
            if len(hands) == N:
                return np.array(hands, dtype=int)
    return None


def new_buys(view):
    # A newly bought card is unavailable on the active turn. A bounded
    # event log with no turn boundary calls for the conservative fallback.
    events = view.events
    boundary = next((e.sequence for e in reversed(events) if e.kind == "END_TURN"), None)
    if boundary is None:
        return view.players[view.context.turn_owner].development_count
    return len(
        {
            e.sequence
            for e in events
            if e.sequence > boundary
            and e.kind == "BUY_DEVELOPMENT_CARD"
            and e.actor == view.context.turn_owner
        }
    )


def card_worlds(view, rng):
    spent = Counter(
        kind
        for _, kind in {(e.sequence, e.kind) for e in view.events if e.kind.startswith("PLAY_")}
    )
    spent["PLAY_KNIGHT"] = sum(p.played_knights for p in view.players)
    deck = [
        i
        for i, name in enumerate(DEVELOPMENT_CARDS)
        for _ in range(
            max(0, view.rules.development_cards[i] - view.development[i] - spent["PLAY_" + name])
        )
    ]
    me, current = view.player_id, view.context.turn_owner
    counts = [p.development_count for p in view.players]
    if sum(counts) - counts[me] > len(deck):
        return None
    own = [i for i, count in enumerate(view.development) for _ in range(count)]
    all_cards = np.zeros((N, 4, 5), dtype=int)
    old = np.zeros_like(all_cards)
    exclude = min(new_buys(view), counts[current])
    for j in range(N):
        shuffled = rng.sample(deck, len(deck))
        for seat in range(4):
            if seat == me:
                cards = rng.sample(own, len(own))
            else:
                cards, shuffled = shuffled[: counts[seat]], shuffled[counts[seat] :]
            for i, face in enumerate(cards):
                all_cards[j, seat, face] += 1
                if seat != current or i >= exclude:
                    old[j, seat, face] += 1
    return all_cards, old


def affordable(hand, bank, cost, ratios, free=0):
    balance = hand - cost
    needed = np.maximum(-balance, 0)
    return (needed <= bank).all(axis=1) & (
        needed.sum(axis=1) <= (np.maximum(balance, 0) // ratios).sum(axis=1) + free
    )


def recipes(view, seat):
    p = view.players[seat]
    opts = dict(point_build_options(view, seat))
    entries = [(tuple(cost), gain, int(cost == ROAD)) for cost, gain in opts.items()]
    if CITY in opts:
        cities = min(p.cities_left, sum(b.owner == seat and b.level == 1 for b in view.buildings))
        if cities >= 2:
            entries.append((tuple(2 * n for n in CITY), 2, 0))
        for other in (SITE, ROAD):
            if other in opts:
                entries.append(
                    (
                        tuple(a + b for a, b in zip(CITY, other, strict=True)),
                        1 + opts[other],
                        int(other == ROAD),
                    )
                )
    return entries


def discard_on_seven(hands, seven, threshold):
    if not seven.any():
        return
    affected = hands[seven].copy()
    totals = affected.sum(axis=2)
    remaining = np.where(totals > threshold, totals // 2, 0)
    while np.any(remaining):
        rows, seats = np.nonzero(remaining)
        piles = affected[rows, seats].argmax(axis=1)
        affected[rows, seats, piles] -= 1
        remaining[rows, seats] -= 1
    hands[seven] = affected


def forecast(view, stock, choices, kind):
    """Return action-by-world incumbent or alternative winner counts in seat order."""
    me, current = view.player_id, view.context.turn_owner
    rng = Random(811279 * 101 + 37 * view.context.version + 513 * view.context.turn_number)
    world_hands = resource_worlds(view, rng)
    cards = card_worlds(view, rng)
    if world_hands is None or cards is None:
        return None
    all_cards, old = cards
    count = len(choices)
    h = np.tile(world_hands, (count, 1, 1))
    ixw = np.tile(np.arange(N), count)
    ixa = np.repeat(np.arange(count), N)
    bank_supply = np.asarray(view.rules.bank_resources)
    roll = np.array(
        [[rng.randint(1, 6) + rng.randint(1, 6) - 2 for _ in range(5)] for _ in range(N)]
    )
    steal_coin = np.array([rng.random() for _ in range(N)])
    accept_coin = np.array([rng.random() for _ in range(N)])
    tiles = []
    for i, action in enumerate(choices):
        group = h[i * N : (i + 1) * N]
        tile = view.robber_tile
        if kind == "robber":
            tile = action.target
            if action.partner is not None:
                hand = group[:, action.partner]
                total = hand.sum(axis=1)
                taken = ((steal_coin * total).astype(int)[:, None] >= hand.cumsum(axis=1)).sum(
                    axis=1
                )
                valid = np.flatnonzero(total > 0)
                group[valid, action.partner, taken[valid]] -= 1
                group[valid, me, taken[valid]] += 1
        else:
            offer = (
                (view.context.offer if action.kind == "ACCEPT_TRADE" else None)
                if kind == "incoming"
                else action
            )
            if offer is not None:
                give, receive = np.array(offer.give), np.array(offer.receive)
                a, b = offer.proposer, offer.recipient
                valid = (group[:, a] >= give).all(1) & (group[:, b] >= receive).all(1)
                if kind == "outgoing":
                    valid &= accept_coin < 0.42
                group[valid, a] += receive - give
                group[valid, b] += give - receive
        tiles.append(tile)
    demand = {
        tile: np.array(
            [
                [d[1] for d in _public_roll_demands(view.board, view.buildings, tile, seat)]
                for seat in range(4)
            ]
        ).transpose(1, 0, 2)
        for tile in set(tiles)
    }
    production = np.array([demand[t] for t in tiles])
    rates = np.array([_port_ratios(view, p) for p in range(4)])
    builds = [recipes(view, seat) for seat in range(4)]
    pips = np.array([1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1])
    nominal = np.einsum(
        "t,tsr->sr",
        pips,
        np.asarray(
            [
                [v[1] for v in _public_roll_demands(view.board, view.buildings, -1, p)]
                for p in range(4)
            ]
        ).transpose(1, 0, 2),
    )
    monopoly = (nominal.sum(axis=0) - nominal).argmax(axis=1)
    points = np.array([p.victory_points for p in view.players]) + all_cards[:, :, 4]
    won = np.full((2, len(h)), -1, dtype=int)
    by_exchange = np.zeros_like(won, dtype=bool)
    by_card = np.zeros(len(h), dtype=bool)
    seats = [current]
    while len(seats) == 1 or seats[-1] != me:
        seats.append((seats[-1] + 1) % 4)
    for turn, seat in enumerate(seats):
        if turn or not view.context.has_rolled:
            dice = roll[ixw, turn]
            demand_now = production[ixa, dice]
            bank = bank_supply - h.sum(axis=1)
            h += demand_now * (demand_now.sum(axis=1) <= bank)[:, None, :]
            discard_on_seven(h, dice == 5, view.rules.robber_discard_threshold)
        gap = view.rules.victory_points - points[ixw, seat]
        if gap.min() > max((v for _, v, _ in builds[seat]), default=0) + 2:
            continue
        hand = h[:, seat]
        bank = bank_supply - h.sum(axis=1)
        ready = (all_cards if turn else old)[ixw, seat].copy()
        if not turn and view.context.has_played_development_card:
            ready[:] = 0
        p = view.players[seat]
        army = not p.has_largest_army and p.played_knights + 1 >= max(
            3, 1 + max(q.played_knights for q in view.players if q.player_id != seat)
        )
        knight = (ready[:, 0] > 0) & army
        cash = gap <= 0
        direct = cash.copy()
        new = cash | (knight & (gap <= 2))
        mono = monopoly[seat]
        mono_hand = hand.copy()
        mono_hand[:, mono] = h[:, :, mono].sum(axis=1)
        for cost, gain, road in builds[seat]:
            if gap.min() > gain + 2:
                continue
            price = np.array(cost)
            exact = (hand >= price).all(axis=1)
            funded = affordable(hand, bank, price, rates[seat])
            meets = gap <= gain
            cash |= meets & funded
            direct |= meets & exact
            new |= (meets | ((gap <= gain + 2) & knight)) & funded
            if not meets.any():
                continue
            if (ready[:, 1] > 0).any():
                new |= meets & (ready[:, 1] > 0) & affordable(hand, bank, price, rates[seat], 2)
            if (ready[:, 2] > 0).any():
                new |= meets & (ready[:, 2] > 0) & affordable(mono_hand, bank, price, rates[seat])
            if road and (ready[:, 3] > 0).any():
                new |= meets & (ready[:, 3] > 0) & affordable(hand, bank, price - ROAD, rates[seat])
        for j, flag in enumerate((cash, new)):
            first = (won[j] < 0) & flag
            won[j, first] = seat
            by_exchange[j, first] = cash[first] & ~direct[first]
            if j:
                by_card[first] = ~cash[first]
    result = {}
    for j, arm in enumerate(ARMS):
        grouped = won[j].reshape(count, N)
        result[arm] = [
            {
                "decision": identity(action),
                "wins": [int((grouped[n] == s).sum()) for s in range(4)],
                "port_wins": int(by_exchange[j, n * N : (n + 1) * N].sum()),
                "card_wins": int(by_card[n * N : (n + 1) * N].sum()) if j else 0,
            }
            for n, action in enumerate(choices)
        ]
    return result


def select(rows, stock_index, seat, kind):
    old = rows[stock_index]["wins"]
    own, rival = old[seat], sum(old) - old[seat]
    best = stock_index
    edge = 0
    for i, candidate in enumerate(rows):
        a = candidate["wins"][seat]
        b = sum(candidate["wins"]) - a
        net = (a - own) + (rival - b)
        if a >= own and b <= rival and net >= (3 if kind == "robber" else 2) and net > edge:
            best, edge = i, net
    return best
