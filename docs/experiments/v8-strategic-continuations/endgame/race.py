"""Bounded, public-information four-seat continuation at a real robber or trade menu."""

from dataclasses import replace
from random import Random

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.incoming_trade_risk import point_build_options, possible_trade_hands
from colonist_rl.public_round_forecast import _public_roll_demands
from colonist_rl.trades import validate_trade_offer

N = 24
CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
SITE = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
CITY_SITE = tuple(a + b for a, b in zip(CITY, SITE, strict=True))
TWO_CITIES = tuple(2 * a for a in CITY)
CARD = (0, 0, 1, 1, 1)
ROWS = np.arange(N)


def late(view):
    return max(view.own_victory_points, *(p.victory_points for p in view.players)) >= 7


def hidden_worlds(view, rng, required):
    me = view.player_id
    possibilities = {}
    for p in view.players:
        seat = p.player_id
        if seat != me:
            possibilities[seat] = possible_trade_hands(view, seat, required.get(seat, (0,) * 5))
            if not possibilities[seat]:
                return None
    unknown = [seat for seat in range(4) if seat != me]
    supply = np.asarray(view.rules.bank_resources)
    hands = []
    for _ in range(24 * N):
        draw = [view.hand if q == me else rng.choice(possibilities[q]) for q in range(4)]
        if (np.sum(draw, axis=0) <= supply).all():
            hands.append(draw)
            if len(hands) == N:
                break
    if len(hands) < N:
        return None
    # Public played Knight counts cover the full game. Other played cards are
    # observed through the bounded log and can only reduce this prior's other pool.
    deck_counts = list(view.rules.development_cards)
    deck_counts[0] -= sum(p.played_knights for p in view.players)
    kinds = ("", "PLAY_YEAR_OF_PLENTY", "PLAY_MONOPOLY", "PLAY_ROAD_BUILDING")
    for i in range(1, 4):
        deck_counts[i] -= len({e.sequence for e in view.events if e.kind.startswith(kinds[i])})
    deck_counts = [a - b for a, b in zip(deck_counts, view.development, strict=True)]
    deck = [kind for kind, count in enumerate(deck_counts) for _ in range(max(0, count))]
    held = sum(view.players[s].development_count for s in unknown)
    if len(deck) < held:
        return None
    hidden_vp = np.zeros((N, 4), dtype=int)
    knights = np.zeros((N, 4), dtype=int)
    future = np.full((N, 6), -1, dtype=int)
    for j in range(N):
        ordered = rng.sample(deck, len(deck))
        hidden_vp[j, me], knights[j, me] = view.development[4], view.development[0]
        pos = 0
        for s in unknown:
            size = view.players[s].development_count
            cards = ordered[pos : pos + size]
            pos += size
            hidden_vp[j, s], knights[j, s] = cards.count(4), cards.count(0)
        draws = ordered[pos : pos + 6]
        future[j, : len(draws)] = draws
    return np.asarray(hands), hidden_vp, knights, future


class Race:
    def __init__(self, view):
        self.view = view
        self.me = view.player_id
        rng = Random(811217 + 37 * view.context.version + 513 * view.context.turn_number)
        required = (
            {view.context.offer.proposer: view.context.offer.give} if view.context.offer else {}
        )
        self.worlds = hidden_worlds(view, rng, required)
        if self.worlds is None:
            return
        self.rolls = np.asarray(
            [[rng.randint(1, 6) + rng.randint(1, 6) - 2 for _ in range(5)] for _ in range(N)]
        )
        self.coin = np.asarray([rng.random() for _ in range(N)])
        self.accept_coin = np.asarray([rng.random() for _ in range(N)])
        self.routes = []
        for p in view.players:
            opts = list(point_build_options(view, p.player_id))
            costs = dict(opts)
            if CITY in costs and SITE in costs:
                opts.append(
                    (tuple(a + b for a, b in zip(CITY, SITE, strict=True)), 1 + costs[SITE])
                )
            if (
                CITY in costs
                and p.cities_left >= 2
                and sum(b.owner == p.player_id and b.level == 1 for b in view.buildings) >= 2
            ):
                opts.append((tuple(2 * n for n in CITY), 2))
            self.routes.append(
                [
                    (
                        np.asarray(cost),
                        value,
                        cost == ROAD or value > (2 if cost not in (CITY, SITE, ROAD) else 1),
                        cost,
                    )
                    for cost, value in sorted(opts, key=lambda pair: (-pair[1], sum(pair[0])))
                ]
            )
        self.production = {}
        self.base = np.asarray([p.victory_points for p in view.players]) + self.worlds[1]
        self.road_holder = next((p.player_id for p in view.players if p.has_longest_road), -1)
        self.army_holder = next((p.player_id for p in view.players if p.has_largest_army), -1)

    def demand(self, tile):
        if tile not in self.production:
            self.production[tile] = np.asarray(
                [
                    [
                        v[1]
                        for v in _public_roll_demands(
                            self.view.board, self.view.buildings, tile, seat
                        )
                    ]
                    for seat in range(4)
                ]
            ).transpose(1, 0, 2)
        return self.production[tile]

    def evaluate(self, *, steal=None, offer=None, outgoing=False):
        v, me = self.view, self.me
        h, _, k, future = self.worlds
        h, k = h.copy(), k.copy()
        point = self.base.copy()
        tile = v.robber_tile
        funded_share = 1.0
        if steal is not None:
            tile, victim = steal.target, steal.partner
            if victim is not None:
                other = h[:, victim, :]
                qty = other.sum(1)
                index = ((self.coin * qty).astype(int)[:, None] >= other.cumsum(1)).sum(1)
                valid = qty > 0
                h[ROWS[valid], victim, index[valid]] -= 1
                h[ROWS[valid], me, index[valid]] += 1
        if offer is not None:
            proposer, recipient = offer.proposer, offer.recipient
            give, receive = np.asarray(offer.give), np.asarray(offer.receive)
            allowed = (h[:, proposer, :] >= give).all(1) & (h[:, recipient, :] >= receive).all(1)
            if outgoing:
                # Compare the partner's immediately funded scoring recipes before and after.
                before = np.zeros(N, int)
                after = np.zeros(N, int)
                for cost, val, _, _ in self.routes[recipient]:
                    before = np.maximum(before, val * (h[:, recipient, :] >= cost).all(1))
                    after = np.maximum(
                        after, val * (h[:, recipient, :] + give - receive >= cost).all(1)
                    )
                allowed &= self.accept_coin < np.where(
                    after > before, 0.85, np.where(after < before, 0.10, 0.42)
                )
            funded_share = float(allowed.mean())
            h[allowed, proposer] += receive - give
            h[allowed, recipient] += give - receive
        start = v.context.turn_owner
        seats = [start]
        while len(seats) == 1 or seats[-1] != me:
            seats.append((seats[-1] + 1) % 4)
        production = self.demand(tile)
        winner = np.full(N, -1)
        road = np.full(N, self.road_holder)
        road_claimed = np.zeros(N, bool)
        army = np.full(N, self.army_holder)
        played = np.tile([p.played_knights for p in v.players], (N, 1))
        purchased = np.zeros(N, int)
        # Fixed root geometry may price its same site/road twice when the focal
        # player acts at both endpoints. Consume city and settlement inventory.
        cities = np.tile(
            [
                min(
                    p.cities_left, sum(b.owner == p.player_id and b.level == 1 for b in v.buildings)
                )
                for p in v.players
            ],
            (N, 1),
        )
        sites = np.tile(
            [int(any(raw == SITE for _, _, _, raw in rs)) for rs in self.routes], (N, 1)
        )
        for ix, seat in enumerate(seats):
            live = winner < 0
            if ix or not v.context.has_rolled:
                dem = production[self.rolls[:, ix]]
                stock = np.asarray(v.rules.bank_resources) - h.sum(1)
                h += dem * (dem.sum(1) <= stock)[:, None, :] * live[:, None, None]
            if ix or not v.context.has_played_development_card:
                ready = live & (k[:, seat] > 0)
                # A simulated player uses a Knight if it gives army immediately.
                rival_max = np.max(np.delete(played, seat, axis=1), axis=1)
                army_take = (
                    ready
                    & (army != seat)
                    & (played[:, seat] + 1 >= 3)
                    & (played[:, seat] + 1 > rival_max)
                )
                displaced = army_take & (army >= 0)
                point[ROWS[displaced], army[displaced]] -= 2
                k[army_take, seat] -= 1
                played[army_take, seat] += 1
                army[army_take] = seat
                point[army_take, seat] += 2
            winner[live & (point[:, seat] >= v.rules.victory_points)] = seat
            available = winner < 0
            for cost, val, claim, raw in self.routes[seat]:
                ncity = int(raw in (CITY, CITY_SITE)) + 2 * int(raw == TWO_CITIES)
                nsite = int(raw in (SITE, CITY_SITE))
                take = (
                    available
                    & (h[:, seat, :] >= cost).all(1)
                    & (cities[:, seat] >= ncity)
                    & (sites[:, seat] >= nsite)
                )
                if claim:
                    take &= ~road_claimed
                    removed = take & (road >= 0)
                    point[ROWS[removed], road[removed]] -= 2
                    road[take] = seat
                    road_claimed[take] = True
                h[take, seat] -= cost
                cities[take, seat] -= ncity
                sites[take, seat] -= nsite
                point[take, seat] += val
                available = available & ~take
            card = np.asarray(CARD)
            take = available & (h[:, seat, :] >= card).all(1) & (future[ROWS, purchased] >= 0)
            draw = future[ROWS, purchased]
            point[take & (draw == 4), seat] += 1
            # A newly bought Knight cannot be played on its owner's current turn.
            k[take & (draw == 0), seat] += 1
            h[take, seat] -= card
            purchased[take] += 1
            winner[(winner < 0) & (point[:, seat] >= v.rules.victory_points)] = seat
        win = [float((winner == i).mean()) for i in range(4)]
        gain = (point - self.base).mean(0)
        opponents = [i for i in range(4) if i != me]
        utility = (
            win[me]
            - sum(win[i] for i in opponents)
            + 0.1 * (gain[me] - max(gain[i] for i in opponents))
        )
        return {
            "value": round(float(utility), 6),
            "winner_share": win,
            "gain": [round(float(i), 3) for i in gain],
            "trade_execution_share": funded_share,
        }


def offer_choices(view, parent):
    yield None
    yield parent
    for seat in view.context.eligible_partners:
        if seat != parent.recipient:
            alt = replace(parent, recipient=seat)
            if validate_trade_offer(alt, view, view.context):
                yield alt
