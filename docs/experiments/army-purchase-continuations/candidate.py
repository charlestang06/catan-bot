"""Experiment-only paired v8 continuations from the acting player's information."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import random
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from itertools import product
from pathlib import Path

from colonist_rl.beliefs import BeliefLedger
from colonist_rl.catanatron_topology import CorrectedBoard
from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.waiting_cost import price_waiting_cost
from colonist_rl.simulator import corrected_game, require_corrected_game
from colonist_rl.training import _MatchDriver
from tools.joint_strategy_match import ChanceTape
from tools.public_fact_replay import (
    candidate_hands,
    make_synthetic_game,
    root_required_bank,
    set_synthetic_hands,
)

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "purchase_continuations_prior_army", HERE.parent / "largest-army-race" / "candidate.py"
)
ARMY = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ARMY
_spec.loader.exec_module(ARMY)

PAIRS = 8
MIN_WIN_MARGIN = 0.125
CHECKPOINT = 16
BUY = "BUY_DEVELOPMENT_CARD"
SITE = "BUILD_SETTLEMENT"
VP = "VICTORY_POINT"


@dataclass(frozen=True)
class ContinuationPrice:
    target: int
    evaluated: bool
    buy_card: bool
    margin: float | None
    reason: str
    worlds: int
    face_counts: dict
    draw_probabilities: dict
    lines: dict
    by_face: dict


def _dict(price):
    return price if isinstance(price, dict) else asdict(price)


def _seed(*parts):
    return int.from_bytes(hashlib.sha256(repr(parts).encode()).digest()[:8], "big")


def _inventory(view):
    return Counter(ARMY._unseen_cards(view))


def _vp_placements(view, supply, reserved):
    """Count VP placements in the three rival hands and unobserved draw/discard slots."""
    rivals = [p for p in view.players if p.player_id != view.player_id]
    slots = [p.development_count for p in rivals]
    free = sum(supply.values()) - sum(slots) - int(reserved is not None)
    if free < 0 or (reserved and supply[reserved] == 0):
        return [], []
    vp = supply[VP] - int(reserved == VP)
    can_buy = any(a.kind == BUY for a in view.legal_actions)
    empty_deck = not can_buy and all(view.hand[i] for i in (2, 3, 4))
    ranges = [
        range(min(vp, n, view.rules.victory_points - 1 - p.victory_points) + 1)
        for n, p in zip(slots, rivals, strict=True)
    ]
    outcomes, weights = [], []
    for placement in product(*ranges):
        rest = vp - sum(placement)
        if 0 <= rest <= free and (not empty_deck or rest == 0):
            weight = math.comb(free, rest)
            for n, k in zip(slots, placement, strict=True):
                weight *= math.comb(n, k)
            outcomes.append((placement, rest))
            weights.append(weight)
    return outcomes, weights


def _face_probabilities(view):
    supply = _inventory(view)
    choices, weights = _vp_placements(view, supply, None)
    free = sum(supply.values()) - sum(
        p.development_count for p in view.players if p.player_id != view.player_id
    )
    if not weights or free <= 0:
        raise ValueError("no feasible public development allocation")
    p_vp = sum(rest * w for (_, rest), w in zip(choices, weights)) / (sum(weights) * free)
    non_vp = sum(supply.values()) - supply[VP]
    return {
        c: p_vp if c == VP else (1 - p_vp) * supply[c] / non_vp if non_vp else 0
        for c in DEVELOPMENT_CARDS
    }


def _deal_cards(env, view, rng, face):
    supply = _inventory(view)
    choices, weights = _vp_placements(view, supply, face)
    if not choices:
        raise ValueError("no public-consistent hidden development hand")
    ((vp_counts, remaining_vp),) = rng.choices(choices, weights=weights, k=1)
    non_vp = [card for card in supply.elements() if card != VP]
    if face is not None and face != VP:
        non_vp.remove(face)
    rng.shuffle(non_vp)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    ps = env.game.state.player_state
    for p, vps in zip(rivals, vp_counts, strict=True):
        cards = Counter(non_vp.pop() for _ in range(p.development_count - vps))
        cards[VP] = vps
        prefix = f"P{p.player_id}_"
        for card in DEVELOPMENT_CARDS:
            ps[prefix + card + "_IN_HAND"] = cards[card]
        ps[prefix + "ACTUAL_VICTORY_POINTS"] = p.victory_points + vps
    deck = non_vp + [VP] * remaining_vp
    rng.shuffle(deck)
    if face is not None:
        deck.append(face)
    if not any(a.kind == BUY for a in view.legal_actions) and all(view.hand[i] for i in (2, 3, 4)):
        deck = []
    return deck


def _public_events(view, seat):
    if seat == view.player_id:
        return view.events
    # The source observer alone may know a discard or stolen resource. The
    # simulator only gets the identity when both observers were entitled to it.
    return tuple(
        replace(e, resource=None)
        if (e.kind == "DISCARD" and e.actor != seat)
        or (e.kind == "STEAL" and seat not in (e.actor, e.recipient))
        else e
        for e in view.events
    )


def _public_floors(events):
    floors = [[0] * 5 for _ in range(4)]
    for e in events:
        if e.kind in ("STEAL", "DISCARD"):
            giver = e.recipient if e.kind == "STEAL" else e.actor
            for j, resource in enumerate(RESOURCES):
                if e.resource in (None, resource):
                    floors[giver][j] = max(0, floors[giver][j] - e.count)
                if e.kind == "STEAL" and e.resource == resource:
                    floors[e.actor][j] += e.count
        elif e.recipient is not None:
            for j, (given, received) in enumerate(zip(e.give, e.receive, strict=True)):
                floors[e.recipient][j] = max(0, floors[e.recipient][j] - given) + received
    return floors


def _ledger(view, seat, own_hand, events, seed):
    totals = tuple(p.resource_count for p in view.players)
    floors = _public_floors(events)
    bounds = []
    for q, total in enumerate(totals):
        if q == seat:
            bounds.append((tuple(own_hand), tuple(own_hand)))
        elif seat == view.player_id:
            b = next(b for b in view.beliefs if b.player_id == q)
            bounds.append((tuple(b.lower), tuple(b.upper)))
        else:
            lo = tuple(floors[q])
            slack = total - sum(lo)
            if slack < 0:
                raise ValueError("public events imply more resources than held")
            bounds.append((lo, tuple(n + slack for n in lo)))
    # Start from an exact empty ledger to avoid sampling a deliberately broad
    # interim distribution. Then initialize only from observer-visible bounds.
    ledger = BeliefLedger(player_count=4, seed=seed, max_particles=16)
    bounds = tuple(bounds)
    global_hand = (
        tuple(sum(lo[j] for lo, _ in bounds) for j in range(5))
        if all(lo == hi for lo, hi in bounds)
        else None
    )
    states, weights, exhaustive = ledger._generate(bounds, totals, global_hand)
    ledger._commit(states, weights, bounds, totals, global_hand, exhaustive)
    return ledger


def _hand_proposals(view, data, rng):
    pools = [
        (view.hand,) if q == view.player_id else possible_trade_hands(view, q) for q in range(4)
    ]
    if not all(pools):
        raise ValueError("no resource hand in a public interval")
    reserve = root_required_bank(data)
    for _ in range(48):
        hands = [rng.choice(pool) for pool in pools]
        bank = tuple(view.rules.bank_resources[j] - sum(h[j] for h in hands) for j in range(5))
        if all(b >= need for b, need in zip(bank, reserve)) and (
            view.bank is None or bank == view.bank
        ):
            yield hands
    yield from candidate_hands(data)


def public_world(view, seed, face=None):
    """Return a synthetic native driver, v8 focal policy and coupled tape for a public root."""
    if view.context.kind != "PLAY_TURN" or not view.context.has_rolled or view.context.free_roads:
        raise ValueError("requires ordinary post-roll turn")
    data = asdict(view)
    env = make_synthetic_game(data)
    state = env.game.state
    state.board = CorrectedBoard.from_board(state.board)
    for road in view.roads:
        state.buildings_by_color[state.colors[road.owner]]["ROAD"].append(
            env._id_to_edge[road.edge]
        )
    env.corrected_topology = env.cache_observations = True
    env.backend_version = corrected_game(env.rules).backend_version
    require_corrected_game(env)
    if env.board != view.board:
        raise ValueError("public board does not match reconstructed layout")
    rng = random.Random(_seed(seed, "hands"))
    deck = _deal_cards(env, view, random.Random(_seed(seed, "development")), face)
    state.development_listdeck = list(deck)
    for hands in _hand_proposals(view, data, rng):
        if (
            view.bank is not None
            and tuple(view.rules.bank_resources[j] - sum(h[j] for h in hands) for j in range(5))
            != view.bank
        ):
            continue
        set_synthetic_hands(env, hands)
        env._observations.clear()
        root = env.observe()
        if root.legal_actions == view.legal_actions:
            break
    else:
        raise ValueError("no public hands reproduce the exact ordered menu")
    for field in ("context", "players", "hand", "development", "buildings", "roads", "robber_tile"):
        if getattr(root, field) != getattr(view, field):
            raise ValueError(f"reconstructed public {field} differs")
    for seat in range(4):
        events = _public_events(view, seat)
        env._events[seat] = list(events)
        env._ledgers[seat] = _ledger(view, seat, hands[seat], events, _seed(seed, seat, "ledger"))
    env._observations.clear()
    focal = view.player_id
    driver = _MatchDriver(env, focal, seed, opponent_lineup=("heuristic",) * 3)
    driver.policies = {q: PlannerPolicy() for q in range(4) if q != focal}
    driver.attempted_turns.add((view.context.turn_number, focal))
    tape = ChanceTape(_seed(seed, "future"), driver, reuse_observations=True)
    # ChanceTape ordinarily shuffles an externally supplied true deck. Install
    # our sampled, already shuffled deck after constructing the turn tape.
    state.development_listdeck = deck
    return driver, PlannerPolicy(), tape


def _continuation(world, choice, target):
    driver, actor, tape = world
    view = driver.view
    seat = view.player_id
    start = view.context.turn_number
    rivals = [p for p in view.players if p.player_id != seat]
    lead_vp = max(p.victory_points for p in rivals)
    leaders = {p.player_id for p in rivals if p.victory_points == lead_vp}
    holder = next((p.player_id for p in view.players if p.has_largest_army), None)
    initial_holder = holder
    took_army = lost_army = claimed_empty = False
    transfers = 0
    first_claim = first_city = first_site = 5
    next_city_vertex = next_site_vertex = None
    move = next(
        a for a in view.legal_actions if a.kind == choice and (choice == BUY or a.target == target)
    )
    for _ in range(5000):
        offset = view.context.turn_number - start
        if offset <= CHECKPOINT and view.player_id == seat:
            if move.kind == "BUILD_CITY":
                first_city = min(first_city, offset // 4)
                if next_city_vertex is None:
                    next_city_vertex = move.target
            if move.kind == SITE and next_site_vertex is None:
                next_site_vertex = move.target
            if move.kind == SITE and move.target == target:
                first_site = min(first_site, offset // 4)
        outcome = tape.step(driver, view, move)
        if offset <= CHECKPOINT:
            after = next(
                (p.player_id for p in outcome.observation.players if p.has_largest_army), None
            )
            if after != holder:
                transfers += 1
                lost_army |= holder == seat
                if after == seat:
                    took_army |= holder is not None
                    claimed_empty |= holder is None
                    first_claim = min(first_claim, offset // 4)
                holder = after
        if outcome.truncated:
            raise RuntimeError("incomplete synthetic continuation")
        if outcome.terminated:
            winner = outcome.winner
            if winner is None or driver.env._actual_vp()[winner] < view.rules.victory_points:
                raise RuntimeError("synthetic finish without native target score")
            within = offset <= CHECKPOINT
            return {
                "win_by_seat": [int(winner == q) for q in range(4)],
                "city": int(first_city <= 4),
                "site": int(first_site <= 4),
                "claimed": int(first_claim <= 4 and initial_holder != seat),
                "claimed_unheld_army": int(claimed_empty),
                "took_army_from_rival": int(took_army),
                "lost_army": int(lost_army),
                "award_changes": transfers,
                "first_new_army_own_turn_capped_5": first_claim,
                "held_at_end": int(holder == seat),
                "army_at_finish": int(outcome.observation.players[seat].has_largest_army),
                "next_city_at_target": int(next_city_vertex == target),
                "next_settlement_at_target": int(next_site_vertex == target),
                "focal_finished": int(within and winner == seat),
                "rival_finished": int(within and winner != seat),
                "leading_rival_finished": int(within and winner in leaders),
                "third_party_finished": int(within and winner != seat and winner not in leaders),
                "first_city_own_turn_capped_5": first_city,
                "first_site_own_turn_capped_5": first_site,
                "rival_finish_table_turn_capped_17": min(17, offset) if winner != seat else 17,
            }
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        move = actor.act(view) if view.player_id == seat else driver.opponent_action()
    raise RuntimeError("synthetic continuation exceeded native step budget")


def _mix(rows, weights):
    return {
        k: (
            [sum(row[k][q] * w for row, w in zip(rows, weights)) for q in range(4)]
            if k == "win_by_seat"
            else sum(row[k] * w for row, w in zip(rows, weights))
        )
        for k in rows[0]
    }


def _schedule(probabilities):
    counts = {card: 1 for card in DEVELOPMENT_CARDS if probabilities.get(card, 0) > 0}
    for _ in range(PAIRS - len(counts)):
        face = max(counts, key=lambda c: PAIRS * probabilities[c] - counts[c])
        counts[face] += 1
    return counts


def price_continuation(view, target, base_price=None, army_price=None):
    base = price_waiting_cost(view, target) if base_price is None else base_price
    if base is None:
        return None
    army = ARMY.price_army_race(view, target, base) if army_price is None else army_price
    army = _dict(army)

    def fallback(reason):
        return ContinuationPrice(target, False, army["buy_card"], None, reason, 0, {}, {}, {}, {})

    if not army["evaluated"]:
        return fallback("outside_previous_army_trigger")
    try:
        probabilities = _face_probabilities(view)
        counts = _schedule(probabilities)
        public_id = json.dumps(asdict(view), sort_keys=True, separators=(",", ":"))
        root_seed = _seed("public-purchase-v1", public_id, target)
        by_face = {}
        for face, count in counts.items():
            rows = {"card": [], "settlement": []}
            for index in range(count):
                world = public_world(view, _seed(root_seed, face, index), face)
                rows["card"].append(_continuation(deepcopy(world), BUY, target))
                rows["settlement"].append(_continuation(world, SITE, target))
            by_face[face] = {arm: _mix(vals, [1 / count] * count) for arm, vals in rows.items()}
    except ValueError as e:
        return fallback(f"public_world_unavailable: {e}")
    lines = {
        arm: _mix([by_face[face][arm] for face in counts], [probabilities[face] for face in counts])
        for arm in ("card", "settlement")
    }
    margin = (
        lines["card"]["win_by_seat"][view.player_id]
        - lines["settlement"]["win_by_seat"][view.player_id]
    )
    decisive = abs(margin) >= MIN_WIN_MARGIN
    return ContinuationPrice(
        target,
        True,
        margin > 0 if decisive else army["buy_card"],
        margin,
        "native_win_margin" if decisive else "retain_previous_in_tie_band",
        PAIRS,
        counts,
        probabilities,
        lines,
        by_face,
    )


class ContinuationPlanner(ARMY.ArmyRacePlanner):
    def _price_settlement(self, view, site, prior_target):
        ordinary = super()._price_settlement(view, site, prior_target)
        record = self.waiting_cost_decision
        if record is None or record.get("army_price") is None:
            return ordinary
        price = price_continuation(view, site.target, record["price"], record["army_price"])
        selected = next(a for a in view.legal_actions if a.kind == BUY) if price.buy_card else site
        record["continuation_price"] = asdict(price)
        record["selected"] = {"kind": selected.kind, "target": selected.target}
        self._priced_purchase = view, selected
        return selected
