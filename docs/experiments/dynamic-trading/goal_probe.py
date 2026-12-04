"""Fork natural stock-V9 turns and try to buy the two missing cards for a city."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import TradeOffer
from colonist_rl.e2e_game import EndToEndGame
from colonist_rl.e2e_v9 import v9_policy_class, verify_v9_release
from colonist_rl.planner.opening_portfolios import _port_ratios
from colonist_rl.planner.priced_trade import _prices
from colonist_rl.planner.v9_trade import _Economy, _sample_hands

HERE = Path(__file__).resolve().parent
CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
BOARDS = tuple((483100000 + i, i) for i in range(4))
ARMS = ("bundle", "singles", "bundle_then_singles")
ROOT_LIMIT = 6


def balance(hand):
    short = tuple(max(0, cost - held) for cost, held in zip(CITY, hand, strict=True))
    spare = tuple(max(0, held - cost) for cost, held in zip(CITY, hand, strict=True))
    return short, spare


def upgrade_target(view, player):
    own = next(p for p in view.players if p.player_id == view.player_id)
    sites = [b.vertex for b in view.buildings if b.owner == view.player_id and b.level == 1]
    if not own.cities_left or not sites:
        return None
    missing, surplus = balance(view.hand)
    if sum(missing) != 2 or sum(surplus) < 2:
        return None
    rates = _port_ratios(view, view.player_id)
    credits = sum(count // ratio for count, ratio in zip(surplus, rates, strict=True))
    if credits >= 2 and (view.bank is None or all(n <= b for n, b in zip(missing, view.bank))):
        return None
    if any(a.kind == "BUILD_SETTLEMENT" for a in view.legal_actions) or player._safe(view):
        return None
    return min(sites)


def next_offer(view, width, declined):
    missing, surplus = balance(view.hand)
    prices = [v for v in _prices(surplus) if sum(v) == width]
    requests = [v for v in _prices(missing) if sum(v) == width]
    best, selected = None, None
    for recipient in view.context.eligible_partners:
        terms = [(p, r) for p in prices for r in requests if (recipient, p, r) not in declined]
        samples = _sample_hands(view, recipient)
        if not terms or not samples:
            continue
        public = next(p for p in view.players if p.player_id == recipient)
        economy = _Economy(view, public)
        give, receive = (np.asarray(x)[:, None, :] for x in zip(*terms, strict=True))
        hands = np.asarray(samples)
        fundable = (hands >= receive).all(axis=-1)
        gain = economy.evaluate(np.maximum(0, hands + give - receive)) - economy.evaluate(hands)
        for i, (price, request) in enumerate(terms):
            can_pay = fundable[i]
            if not can_pay.any():
                continue
            # Use recipient hands sampled from the proposer's own public beliefs.
            rank = (
                (can_pay & (gain[i] > 0)).mean(),
                can_pay.mean(),
                gain[i, can_pay].mean(),
                -public.victory_points,
                -(recipient - view.player_id) % 4,
            )
            if best is None or rank > best:
                best = rank
                selected = TradeOffer(
                    f"goal-{view.context.version}", view.player_id, recipient, price, request
                )
    return selected


def try_plan(root_env, root_policies, target, arm):
    env, policies = deepcopy((root_env, root_policies))
    view = env.observe()
    assert view == root_env.observe()
    actor = view.player_id
    proposals, declined = [], set()
    widths = {"bundle": (2,), "singles": (1, 1, 1), "bundle_then_singles": (2, 1, 1)}[arm]
    for width in widths:
        if sum(balance(view.hand)[0]) == 0:
            break
        offer = next_offer(view, width, declined)
        if offer is None:
            if arm == "bundle_then_singles" and width == 2:
                continue
            break
        terms = (offer.recipient, offer.give, offer.receive)
        reply_view = env.offer_trade(offer)
        response = policies[offer.recipient].act(reply_view)
        accepted = response.kind == "ACCEPT_TRADE"
        if not accepted:
            assert response.kind == "REJECT_TRADE"
            declined.add(terms)
        prior = view.hand
        view = env.step(response).observation
        assert view.player_id == actor and view.hand == tuple(
            h + (r - g if accepted else 0)
            for h, r, g in zip(prior, offer.receive, offer.give, strict=True)
        )
        proposals.append(
            {
                "recipient": offer.recipient,
                "give": offer.give,
                "receive": offer.receive,
                "accepted": accepted,
            }
        )
    missing = sum(balance(view.hand)[0])
    built = False
    if not missing:
        move = next(a for a in view.legal_actions if a.kind == "BUILD_CITY" and a.target == target)
        env.step(move)
        built = any(
            b.owner == actor and b.vertex == target and b.level == 2
            for b in env.observe(actor).buildings
        )
        assert built
    return {"proposals": proposals, "missing_after_trade": missing, "built_city": built}


def collect(job):
    board, focal = job
    torch.set_num_threads(1)
    stock = v9_policy_class()
    policies = [stock() for _ in range(4)]
    game = EndToEndGame(board, chance_seed=board * 4 + focal)
    candidates, seen = [], set()
    stock_turns = {}
    trace = hashlib.sha256()
    with torch.inference_mode():
        while not game.done:
            view, offers = game.decision()
            actor, turn = view.player_id, game.turns
            if len(candidates) < ROOT_LIMIT and offers and turn not in seen:
                seen.add(turn)
                target = upgrade_target(view, policies[actor])
                if target is not None:
                    # Fix root and save original responder memories before any experiments.
                    candidates.append((deepcopy(game._env), deepcopy(policies), target))
                    stock_turns[turn] = []
            idx = game.stock_index(policies[actor])
            n = len(view.legal_actions)
            choice = view.legal_actions[idx] if idx < n else offers[idx - n]
            if turn in stock_turns:
                if idx >= n:
                    move = {
                        "kind": "PROPOSE_TRADE",
                        "recipient": choice.recipient,
                        "give": choice.give,
                        "receive": choice.receive,
                    }
                else:
                    move = {"kind": choice.kind}
                    if choice.target is not None:
                        move["target"] = choice.target
                    if choice.kind == "MARITIME_TRADE":
                        move.update(give=choice.give, receive=choice.receive)
                stock_turns[turn].append({"actor": actor, **move})
            trace.update(repr((actor, choice)).encode() + b"\n")
            game.step(idx)
        baseline = json.loads((HERE / "pilot-results.json").read_text())["games"]
        archived = next(r for r in baseline if r["board_seed"] == board and r["arm"] == "stock")
        if trace.hexdigest() != archived["action_trace_sha256"]:
            raise ValueError("stock prefix collection changed the archive trajectory")
        rows = []
        for env, responders, target in candidates:
            root = env.observe()
            stock_moves = stock_turns[root.context.turn_number]
            stock_cities = [
                move["target"]
                for move in stock_moves
                if move["actor"] == root.player_id and move["kind"] == "BUILD_CITY"
            ]
            rows.append(
                {
                    "actor": root.player_id,
                    "turn": root.context.turn_number,
                    "version": root.context.version,
                    "target": target,
                    "hand": root.hand,
                    "shortfall": balance(root.hand)[0],
                    "stock": {
                        "built_any_city": bool(stock_cities),
                        "built_target": target in stock_cities,
                        "actual_moves": stock_moves,
                    },
                    "arms": {arm: try_plan(env, responders, target, arm) for arm in ARMS},
                }
            )
    return {
        "board": board,
        "chance_seed": board * 4 + focal,
        "examined_turns_with_offer_menu": len(seen),
        "stock_trace": trace.hexdigest(),
        "roots": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    release = verify_v9_release()
    with ProcessPoolExecutor(args.workers) as pool:
        boards = list(pool.map(collect, BOARDS))
    summary = {}
    for arm in ARMS:
        result = Counter()
        for b in boards:
            for root in b["roots"]:
                trial = root["arms"][arm]
                result["roots"] += 1
                result["offers"] += len(trial["proposals"])
                result["accepted"] += sum(p["accepted"] for p in trial["proposals"])
                result[
                    ("built", "one_card_short", "two_cards_short")[trial["missing_after_trade"]]
                ] += 1
        summary[arm] = dict(result)
    assert release == verify_v9_release()
    args.output.write_text(
        json.dumps({"release": release, "summary": summary, "boards": boards}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
