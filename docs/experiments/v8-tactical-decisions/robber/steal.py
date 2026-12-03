"""Enumerate stolen resources and public-compatible near-term winning purchases."""

import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from random import Random

import numpy as np

from colonist_rl.contracts import DEVELOPMENT_CARDS, Road
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.settlement_sites import connectable_road_edges

PREVIOUS = Path(__file__).resolve().parents[2] / "v8-routes-to-ten/defense"
sys.path.insert(0, str(PREVIOUS))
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

ARMS = ("uniform", "belief")
DRAW_COST = np.array((0, 0, 1, 1, 1))
ROAD_COST = np.array(ROAD)


def hand_weights(view, hands):
    discrepancy = np.zeros(len(hands))
    for b in view.beliefs:
        if b.player_id == view.player_id:
            continue
        deviation = hands[:, b.player_id] - np.array(b.expected)
        discrepancy += ((deviation**2) / (np.array(b.variance) + 1.0)).sum(axis=1)
    likelihood = np.exp(-0.25 * (discrepancy - discrepancy.min()))
    equal = np.full(len(hands), 1 / len(hands))
    return {"uniform": equal, "belief": 0.5 * equal + 0.5 * likelihood / likelihood.sum()}


def thefts(hands, action, me):
    """One row per feasible world and stolen resource. A cardless steal is a no-op."""
    victim = action.partner
    if victim is None:
        return hands.copy(), np.arange(len(hands)), np.ones(len(hands))
    hand = hands[:, victim]
    total = hand.sum(axis=1)
    world, resource = np.nonzero(hand)
    no_card = np.flatnonzero(total == 0)
    weights = hand[world, resource] / total[world]
    active = np.arange(len(world))
    origins = np.r_[world, no_card]
    result = hands[origins].copy()
    result[active, victim, resource] -= 1
    result[active, me, resource] += 1
    weights = np.r_[weights, np.ones(len(no_card))]
    assert np.allclose(np.bincount(origins, weights, minlength=len(hands)), 1)
    return result, origins, weights


def two_roads(view, seat):
    """A legal ordered pair of new edges that transfers Longest Road to this seat."""
    p = view.players[seat]
    required = max(5, 1 + max(q.longest_road for q in view.players if q.player_id != seat))
    own = [r.edge for r in view.roads if r.owner == seat]
    if p.has_longest_road or p.roads_left < 2 or len(own) + 2 < required:
        return None
    blocks = tuple(sorted(b.vertex for b in view.buildings if b.owner != seat))
    for a in connectable_road_edges(view.board, view.buildings, view.roads, seat):
        extended = (*view.roads, Road(a, seat))
        for b in connectable_road_edges(view.board, view.buildings, extended, seat):
            if _trail(view.board, tuple(sorted((*own, a, b))), blocks) >= required:
                return a, b
    return None


def projects(view, seat):
    entries = [(np.array(cost), points, roads) for cost, points, roads in recipes(view, seat)]
    path = None
    if not any(roads and np.array_equal(cost, ROAD_COST) for cost, _, roads in entries):
        path = two_roads(view, seat)
        if path is not None:
            entries.append((2 * ROAD_COST, 2, 2))
    return entries, path


def funded(hands, seat, bank, price, ratio, ready, roads):
    hand = hands[:, seat]
    plain = affordable(hand, bank, price, ratio)
    method = np.where(plain, 0, -1)
    if roads and ready[:, 3].any():
        use = (
            (method < 0)
            & (ready[:, 3] > 0)
            & affordable(hand, bank, price - roads * ROAD_COST, ratio)
        )
        method[use] = 3
    if ready[:, 1].any():
        use = (method < 0) & (ready[:, 1] > 0) & affordable(hand, bank, price, ratio, 2)
        method[use] = 1
    if ready[:, 2].any():
        # Declaration depends only on public board production.
        mono = ready[:, 5]
        stronger = hand.copy()
        idx = np.arange(len(hand))
        stronger[idx, mono] = hands.sum(axis=1)[idx, mono]
        use = (method < 0) & (ready[:, 2] > 0) & affordable(stronger, bank, price, ratio)
        method[use] = 2
    return plain, method


def pay(hands, seat, ratio, plan, take, mono, supply):
    """Pay one funded, preselected plan before using the latent draw probability."""
    price, method = (p[take] for p in plan)
    group = hands[take].copy()
    hand = group[:, seat]
    bank = supply - group.sum(axis=1)
    m = np.flatnonzero(method == 2)
    amounts = group[m, :, mono].sum(axis=1)
    group[m, :, mono] = 0
    hand[m, mono] = amounts
    for _ in range(2):
        indices = np.flatnonzero((method == 1) & (bank.sum(axis=1) > 0))
        eligible = np.where(bank[indices] > 0, price[indices] - hand[indices], -100)
        want = eligible.argmax(axis=1)
        bank[indices, want] -= 1
        hand[indices, want] += 1
    for need in range(5):
        while (hand[:, need] < price[:, need]).any():
            indices = np.flatnonzero(hand[:, need] < price[:, need])
            spare = (hand[indices] - price[indices]) >= ratio
            assert spare.any(axis=1).all() and (bank[indices, need] > 0).all()
            donor = np.where(spare, ratio, 100).argmin(axis=1)
            hand[indices, donor] -= ratio[donor]
            bank[indices, donor] += ratio[donor]
            hand[indices, need] += 1
            bank[indices, need] -= 1
    hand -= price
    assert (group >= 0).all()
    hands[take] = group


def opportunities(hands, seat, gap, bank, ratio, ready, options, army):
    zero = np.zeros(5, dtype=int)
    instant = gap <= 0
    method = np.full(len(hands), -1)
    price_to_pay = np.zeros((len(hands), 5), int)
    knight = (ready[:, 0] > 0) & army
    for price, gain, roads in [(zero, 0, 0), *options]:
        for draw in (False, True):
            missing = gap - gain - int(draw)
            eligible = (
                (missing == 0) | (knight & (missing == 2))
                if draw
                else (missing <= 0) | (knight & (missing <= 2))
            )
            if not eligible.any():
                continue
            plain, payment = funded(
                hands, seat, bank, price + DRAW_COST if draw else price, ratio, ready, roads
            )
            if draw:
                use = (method < 0) & (
                    ((missing == 0) & (payment >= 0)) | ((missing == 2) & knight & plain)
                )
                method[use] = payment[use]
                price_to_pay[use] = price + DRAW_COST
                price_to_pay[use & (payment == 3)] -= roads * ROAD_COST
            else:
                instant |= ((missing <= 0) & (payment >= 0)) | ((missing <= 2) & knight & plain)
    return instant, method >= 0, (price_to_pay, method)


def stock_cards(view, held):
    spent = Counter(
        k for _, k in {(e.sequence, e.kind) for e in view.events if e.kind.startswith("PLAY_")}
    )
    spent["PLAY_KNIGHT"] = sum(p.played_knights for p in view.players)
    left = np.array(
        [
            v - spent["PLAY_" + name]
            for name, v in zip(DEVELOPMENT_CARDS, view.rules.development_cards, strict=True)
        ]
    ) - held.sum(axis=1)
    assert (left >= 0).all()
    return left


def forecast(view, actions):
    seed = 81132071 + 193 * view.context.version + 17 * view.context.turn_number
    rng = Random(seed)
    hands = resource_worlds(view, rng)
    cards = card_worlds(view, rng)
    if hands is None or cards is None:
        return None
    held, old = cards
    odds = hand_weights(view, hands)
    me = view.player_id
    assert me == view.context.turn_owner
    hand_rows, worlds, local_weights, which = [], [], [], []
    for j, a in enumerate(actions):
        rows, world, weights = thefts(hands, a, me)
        hand_rows.append(rows)
        worlds.extend(world)
        local_weights.extend(weights)
        which.extend([j] * len(rows))
    h = np.concatenate(hand_rows)
    iw, ia = np.array(worlds), np.array(which)
    weight = np.array(local_weights)
    supply = np.array(view.rules.bank_resources)
    stock = stock_cards(view, held)
    remaining = stock.sum(axis=1)[iw].copy()
    vps = stock[iw, 4]
    rolls = np.array(
        [[rng.randint(1, 6) + rng.randint(1, 6) - 2 for _ in range(4)] for _ in range(N)]
    )
    tiles = sorted({a.target for a in actions})

    def demand(tile):
        return np.array(
            [
                [x[1] for x in _public_roll_demands(view.board, view.buildings, tile, s)]
                for s in range(4)
            ]
        ).transpose(1, 0, 2)

    outputs = np.array([demand(t) for t in tiles])
    tile_idx = np.asarray([tiles.index(a.target) for a in actions])[ia]
    default = demand(-1)
    production = np.einsum("i,isp->sp", (1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1), default)
    mono = (production.sum(axis=0) - production).argmax(axis=1)
    surviving = np.ones(len(h))
    values = {
        k: np.zeros((len(h), 4)) for k in ("wins", "can_fund", "purchase", "draw_wins", "instant")
    }
    paths = {}
    for distance in range(4):
        seat = (me + distance) % 4
        if distance or not view.context.has_rolled:
            dice = rolls[iw, distance]
            incoming = outputs[tile_idx, dice]
            bank = supply - h.sum(axis=1)
            h += incoming * (incoming.sum(axis=1) <= bank)[:, None, :]
            discard_on_seven(h, dice == 5, view.rules.robber_discard_threshold)
        p = view.players[seat]
        gap = view.rules.victory_points - p.victory_points - held[iw, seat, 4]
        if gap.min() > 6:
            continue
        options, pair = projects(view, seat)
        paths[str(seat)] = pair
        ready = (old if distance == 0 else held)[iw, seat].copy()
        if not distance and view.context.has_played_development_card:
            ready[:] = 0
        ready = np.column_stack((ready, np.full(len(h), mono[seat])))
        army = not p.has_largest_army and p.played_knights + 1 >= max(
            3, 1 + max(q.played_knights for q in view.players if q.player_id != seat)
        )
        sure, funded_draw, plan = opportunities(
            h,
            seat,
            gap,
            supply - h.sum(axis=1),
            np.array(_port_ratios(view, seat)),
            ready,
            options,
            army,
        )
        affordable_draw = funded_draw & (remaining > 0)
        take = ~sure & affordable_draw
        if (take & (surviving > 0)).any():
            pay(
                h,
                seat,
                np.array(_port_ratios(view, seat)),
                plan,
                take & (surviving > 0),
                mono[seat],
                supply,
            )
        prob = np.divide(vps, remaining, out=np.zeros(len(h)), where=remaining > 0).clip(0, 1)
        gain = surviving * sure
        by_buy = surviving * take * prob
        values["wins"][:, seat] = gain + by_buy
        values["draw_wins"][:, seat] = by_buy
        values["can_fund"][:, seat] = affordable_draw
        values["purchase"][:, seat] = surviving * take
        values["instant"][:, seat] = gain
        surviving -= gain + by_buy
        # Later opportunities are conditional on earlier speculative draws having missed.
        remaining -= take
    result = {}
    for key, hand_prob in odds.items():
        mass = weight * hand_prob[iw]
        grouped = {
            k: np.column_stack(
                [np.bincount(ia, mass * col, minlength=len(actions)) for col in scores.T]
            )
            for k, scores in values.items()
        }
        result[key] = [
            {"decision": identity(a), **{k: x[i].round(8).tolist() for k, x in grouped.items()}}
            for i, a in enumerate(actions)
        ]
    return result, paths


def choose(rows, stock_idx, me):
    before = rows[stock_idx]["wins"]
    first = (me + 1) % 4
    rival = sum(before) - before[me]
    ranked = []
    for i, candidate in enumerate(rows):
        w = candidate["wins"]
        reduction = rival - (sum(w) - w[me])
        if reduction >= 0.04 and w[me] >= before[me] and w[first] <= before[first]:
            ranked.append((reduction, w[me], -i, i))
    return max(ranked)[-1] if ranked else stock_idx


def public_history(view, seen):
    for e in view.events:
        if e.kind.startswith("PLAY_"):
            seen[(e.sequence, e.kind)] = e
    local = {(e.sequence, e.kind): e for e in view.events}
    return replace(view, events=tuple(item for _, item in sorted((seen | local).items())))


def checks():
    h = np.zeros((2, 4, 5), int)
    h[:, 1] = [3, 0, 0, 1, 0]
    from colonist_rl.contracts import Action

    updated, worlds, p = thefts(h, Action("MOVE_ROBBER", 1, partner=1), 0)
    assert np.allclose(p, [0.75, 0.25, 0.75, 0.25]) and np.array_equal(
        updated.sum(1), h[worlds].sum(1)
    )
    assert not np.any(thefts(h, Action("MOVE_ROBBER", 1), 0)[0] != h)
    ready = np.zeros((1, 6), int)
    cards = np.zeros((1, 4, 5), int)
    cards[0, 1] = (4, 0, 1, 1, 0)
    bank = np.full((1, 5), 10)
    result = opportunities(cards, 1, np.array([1]), bank, np.full(5, 4), ready, [], False)
    assert not result[0][0] and result[1][0]
    bank[:, 4] = 0
    assert not opportunities(cards, 1, np.array([1]), bank, np.full(5, 4), ready, [], False)[1][0]
    cases = [
        {"wins": x}
        for x in ([0, 0.3, 0.1, 0], [0.2, 0.4, 0, 0], [0, 0.29, 0.09, 0], [0, 0.24, 0.1, 0])
    ]
    assert choose(cases, 0, 0) == 3 and choose(cases[:3], 0, 0) == 0
