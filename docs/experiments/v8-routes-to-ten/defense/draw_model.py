"""Frozen follow-up to the primary four-seat model with an unpeeked terminal development draw.

The action-by-world loop mirrors the frozen primary evaluator to preserve its original
prospective tape. The verifier checks that disabling purchases reproduces it at the anchor.
"""

from collections import Counter
from random import Random

import numpy as np
from model import (
    ROAD,
    N,
    _port_ratios,
    _public_roll_demands,
    affordable,
    card_worlds,
    discard_on_seven,
    identity,
    recipes,
    resource_worlds,
)

from colonist_rl.contracts import DEVELOPMENT_CARDS

COST = np.array((0, 0, 1, 1, 1))


def undealt(view, held, rng):
    spent = Counter(
        kind
        for _, kind in {(e.sequence, e.kind) for e in view.events if e.kind.startswith("PLAY_")}
    )
    spent["PLAY_KNIGHT"] = sum(p.played_knights for p in view.players)
    stock = np.array(
        [
            view.rules.development_cards[i] - spent["PLAY_" + name]
            for i, name in enumerate(DEVELOPMENT_CARDS)
        ]
    )
    result = np.full((N, 5), -1)
    for row in range(N):
        unseen = stock - held[row].sum(axis=0)
        assert (unseen >= 0).all()
        faces = [i for i, count in enumerate(unseen) for _ in range(count)]
        rng.shuffle(faces)
        sample = faces[:5]
        result[row, : len(sample)] = sample
    return result


def purchase(hands, seat, ratios, bank, ready, monopoly, gap, army, road):
    """Return payment and played card before the caller reads the next deck face."""
    changes = [(None, None)] if gap == 1 else []
    if gap == 1 and ready[1]:
        changes.append((1, None))
    if gap == 1 and ready[2]:
        changes.append((2, None))
    if gap == 3 and ready[0] and army:
        changes.append((0, "army"))
    if gap == 3 and ready[3] and road:
        changes.append((3, "road"))
    for face, award in changes:
        holdings = hands.copy()
        hand = holdings[seat]
        stock = bank.copy()
        if face == 1:
            for _ in range(min(2, int(stock.sum()))):
                deficit = (COST - hand).clip(0)
                eligible = np.flatnonzero(stock > 0)
                take = int(eligible[np.argmax(deficit[eligible])])
                hand[take] += 1
                stock[take] -= 1
        elif face == 2:
            count = int(holdings[:, monopoly].sum())
            holdings[:, monopoly] = 0
            hand[monopoly] = count
        if not affordable(hand[None, :], stock[None, :], COST, ratios)[0]:
            continue
        used_port = False
        for need in np.flatnonzero(hand < COST):
            while hand[need] < COST[need]:
                donors = np.flatnonzero(hand - COST >= ratios)
                donor = int(donors[np.argmin(ratios[donors])])
                assert stock[need] > 0
                hand[donor] -= ratios[donor]
                stock[donor] += ratios[donor]
                stock[need] -= 1
                hand[need] += 1
                used_port = True
        hand -= COST
        assert (holdings >= 0).all()
        return holdings, face, award, used_port
    return None


def forecast(view, stock, choices, kind, *, allow_buy=True):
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
    draws = undealt(view, all_cards, Random(81127419 + 223 * view.context.version))
    deck_index = np.zeros(len(h), dtype=int)
    attempted = np.zeros((len(h), 4), dtype=bool)
    winning_buy = np.full(len(h), -1, dtype=int)
    extra_point = np.zeros((len(h), 4), dtype=int)
    spent_card = np.zeros((len(h), 4, 5), dtype=int)
    award_owner = {
        award: np.full(len(h), next((p.player_id for p in view.players if getattr(p, flag)), -1))
        for award, flag in (("army", "has_largest_army"), ("road", "has_longest_road"))
    }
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
        gap = view.rules.victory_points - points[ixw, seat] - extra_point[:, seat]
        if gap.min() > max((v for _, v, _ in builds[seat]), default=0) + 3:
            continue
        hand = h[:, seat]
        bank = bank_supply - h.sum(axis=1)
        ready = np.maximum(0, (all_cards if turn else old)[ixw, seat] - spent_card[:, seat])
        if not turn and view.context.has_played_development_card:
            ready[:] = 0
        p = view.players[seat]
        army = not p.has_largest_army and p.played_knights + 1 >= max(
            3, 1 + max(q.played_knights for q in view.players if q.player_id != seat)
        )
        knight = (ready[:, 0] > 0) & army & (award_owner["army"] != seat)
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
            adjusted = gain - (
                2 * (award_owner["road"] == seat) if road or (cost != ROAD and gain >= 3) else 0
            )
            meets = gap <= adjusted
            cash |= meets & funded
            direct |= meets & exact
            new |= (meets | ((gap <= adjusted + 2) & knight)) & funded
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
        possible = (won[1] < 0) & (~attempted[:, seat]) & ((gap == 1) | (gap == 3))
        if allow_buy and possible.any():
            may_road = any(raw == ROAD for raw, _, _ in builds[seat])
            for i in np.flatnonzero(possible & (deck_index < 5)):
                # A remaining deck size is public. The face can be used only after the choice.
                left = int((draws[ixw[i]] >= 0).sum())
                if deck_index[i] >= left:
                    continue
                plan = purchase(
                    h[i],
                    seat,
                    rates[seat],
                    bank[i],
                    ready[i],
                    mono,
                    gap[i],
                    army and award_owner["army"][i] != seat,
                    may_road and award_owner["road"][i] != seat,
                )
                if plan is None:
                    continue
                paid, used, award, used_port = plan
                h[i] = paid
                if used is not None:
                    spent_card[i, seat, used] += 1
                if award:
                    prior = award_owner[award][i]
                    if prior >= 0:
                        extra_point[i, prior] -= 2
                    award_owner[award][i] = seat
                    extra_point[i, seat] += 2
                attempted[i, seat] = True
                drawn = draws[ixw[i], deck_index[i]]
                deck_index[i] += 1
                if drawn == 4:
                    won[1, i] = seat
                    winning_buy[i] = seat
                    by_card[i] = used is not None
                    by_exchange[1, i] = used_port
    result = {}
    for j, arm in ((1, "cards"),):
        grouped = won[j].reshape(count, N)
        result[arm] = [
            {
                "decision": identity(action),
                "attempted_draws": attempted[n * N : (n + 1) * N].sum(axis=0).tolist(),
                "winning_draws": [
                    int((winning_buy[n * N : (n + 1) * N] == s).sum()) for s in range(4)
                ],
                "wins": [int((grouped[n] == s).sum()) for s in range(4)],
                "port_wins": int(by_exchange[j, n * N : (n + 1) * N].sum()),
                "card_wins": int(by_card[n * N : (n + 1) * N].sum()) if j else 0,
            }
            for n, action in enumerate(choices)
        ]
    return result
