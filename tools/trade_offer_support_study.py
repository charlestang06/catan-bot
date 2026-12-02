"""Compare incoming-offer support with frozen incumbent responses."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations_with_replacement, product
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES, Observation, TradeOffer
from colonist_rl.incoming_trade_risk import IncomingTradeRiskPolicy, _bounded_hands
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites
from colonist_rl.simulator import corrected_game, require_corrected_game
from colonist_rl.trades import validate_trade_offer
from colonist_rl.training import _MatchDriver
from tools.incoming_trade_study import LINEUP, _branch, _public_points, _write

BOARDS = tuple(range(169140000, 169140012))
ARMS = ("heuristic", "recipe")
CHANCE_DRAWS = 2
SUPPORT_GATE = {"boards": 6, "focal_seats": 3, "terms": 6}
PILOT_GATE = {"boards": 3, "focal_seats": 2, "terms": 3}

_WEIGHTS = {"BUILD_CITY": 3, "BUILD_SETTLEMENT": 3, "BUY_DEVELOPMENT_CARD": 2, "BUILD_ROAD": 1}
_SINGLES = tuple(tuple(int(i == j) for i in range(len(RESOURCES))) for j in range(len(RESOURCES)))
_PAIRS = tuple(
    tuple(n + m for n, m in zip(single, other))
    for single, other in combinations_with_replacement(_SINGLES, 2)
)
_TERMS = tuple(
    (give, receive)
    for left, right in ((_SINGLES, _SINGLES), (_PAIRS, _SINGLES), (_SINGLES, _PAIRS))
    for give, receive in product(left, right)
    if not any(n and m for n, m in zip(give, receive))
)
_OUTCOMES = (
    "proposer_point_before_end_of_turn",
    "proposer_won_before_focal_end",
    "focal_vp_change",
    "focal_won",
)


def _funds(hand, cost):
    return all(h >= c for h, c in zip(hand, cost))


def _after(hand, give, receive):
    return tuple(h - g + r for h, g, r in zip(hand, give, receive))


def _recipes(view, seat):
    player = next(p for p in view.players if p.player_id == seat)
    geometry = view.board, view.buildings, view.roads, seat
    options = {
        "BUILD_CITY": player.cities_left
        and any(b.owner == seat and b.level == 1 for b in view.buildings),
        "BUILD_SETTLEMENT": player.settlements_left and connected_settlement_sites(*geometry),
        "BUILD_ROAD": player.roads_left and connectable_road_edges(*geometry),
        "BUY_DEVELOPMENT_CARD": True,
    }
    return tuple(
        (PUBLIC_BUILD_COSTS[kind], _WEIGHTS[kind]) for kind, exists in options.items() if exists
    )


def _utility(hand, recipes):
    gain = 0
    for cost, weight in recipes:
        missing = sum(max(0, c - h) for c, h in zip(cost, hand))
        gain += (3 if missing == 0 else 1 if missing == 1 else 0) * weight
    return gain


def _recipient_hands(belief, total):
    hands = _bounded_hands(belief.lower, belief.upper, total)
    size = min(len(hands), 12)
    return tuple(hands[(2 * i + 1) * len(hands) // (2 * size)] for i in range(size))


def recipe_offer(view: Observation) -> TradeOffer | None:
    """Select a mutual recipe improvement from the acting player's view."""
    context = view.context
    if (
        context.kind != "PLAY_TURN"
        or context.actor != context.turn_owner
        or context.actor != view.player_id
        or not context.has_rolled
        or context.free_roads
        or context.offer is not None
        or not any(view.hand)
    ):
        return None
    own_recipes = _recipes(view, view.player_id)
    own_utility = _utility(view.hand, own_recipes)
    preserved = {PUBLIC_BUILD_COSTS[a.kind] for a in view.legal_actions if a.kind in _WEIGHTS}
    candidates = []
    for give, receive in _TERMS:
        if not _funds(view.hand, give):
            continue
        after = _after(view.hand, give, receive)
        own_gain = _utility(after, own_recipes) - own_utility
        if own_gain > 0 and all(_funds(after, cost) for cost in preserved):
            candidates.append((give, receive, own_gain))
    if not candidates:
        return None

    beliefs = {b.player_id: b for b in view.beliefs}
    players = {p.player_id: p for p in view.players}
    best, best_score = None, None
    for seat in sorted(context.eligible_partners, key=lambda p: (p - view.player_id) % 4):
        belief = beliefs.get(seat)
        if belief is None or not (hands := _recipient_hands(belief, players[seat].resource_count)):
            continue
        recipient_recipes = _recipes(view, seat)
        worlds = tuple((hand, _utility(hand, recipient_recipes)) for hand in hands)
        for give, receive, own_gain in candidates:
            if not _funds(belief.upper, receive):
                continue
            gains = [
                _utility(_after(hand, receive, give), recipient_recipes) - before
                for hand, before in worlds
                if _funds(hand, receive)
            ]
            positive = [gain for gain in gains if gain > 0]
            if 4 * len(positive) < len(hands):
                continue
            score = (
                own_gain * len(positive) / len(hands),
                sum(positive) / len(hands),
                -sum(give) - sum(receive),
            )
            if best is None or score > best_score:
                best_score = score
                best = TradeOffer(
                    f"recipe-{view.player_id}-{context.version}",
                    view.player_id,
                    seat,
                    give,
                    receive,
                )
    if best is not None and not validate_trade_offer(best, view, context):
        raise ValueError("recipe proposer emitted an illegal offer")
    return best


class RecipeOfferOpponent(HeuristicPolicy):
    """Keep the existing H policy, including its proposal RNG consumption."""

    def propose(self, view):
        super().propose(view)
        return recipe_offer(view)


def _sample_branches(driver, view, board, actor, accept, reject):
    # Paired streams start from the same RNG state. Event consumption can diverge.
    seeds = [
        (board * 1_000_000 + view.player_id * 100_000 + view.context.turn_number) * 16 + draw
        for draw in range(CHANCE_DRAWS)
    ]
    return {
        "before": observation_to_dict(view),
        "chance_seeds": seeds,
        "accept": [_branch(driver, accept, seed, actor) for seed in seeds],
        "reject": [_branch(driver, reject, seed, actor) for seed in seeds],
    }


def _game(board, arm, focal):
    actor = IncomingTradeRiskPolicy(response="raw")
    score = IncomingTradeRiskPolicy(parent=actor.parent, response="score")
    risk = IncomingTradeRiskPolicy(parent=actor.parent, response="risk")
    env = corrected_game()
    env.reset(seed=board)
    require_corrected_game(env)
    driver = _MatchDriver(env, focal, board, baseline="heuristic", opponent_lineup=LINEUP)
    if arm == "recipe":
        driver.policies = {p: RecipeOfferOpponent(board + p) for p in driver.policies}

    incoming = []
    seen = set()
    while True:
        driver.maybe_offer()
        view = driver.view
        if view.player_id != focal:
            opponent = driver.opponent_action()
            root = next(a for a in view.legal_actions if a == opponent)
        else:
            root = actor.act(view)
            if view.context.kind == "TRADE_RESPONSE":
                menu = {action.kind: action for action in view.legal_actions}
                offer = view.context.offer
                accepted = root.kind == "ACCEPT_TRADE"
                affordable = "ACCEPT_TRADE" in menu
                proposer_vp = _public_points(view, offer.proposer)
                late = proposer_vp >= view.rules.victory_points - 3
                veto = risk.respond(view, root).kind != root.kind
                row = {
                    "offer_id": offer.offer_id,
                    "proposer": offer.proposer,
                    "turn": view.context.turn_number,
                    "version": view.context.version,
                    "proposer_public_vp": proposer_vp,
                    "give": offer.give,
                    "receive": offer.receive,
                    "affordable": affordable,
                    "accepted": accepted,
                    "risk_veto": veto,
                    "score_veto": score.respond(view, root).kind != root.kind,
                }
                stratum = ("late" if late else "early", "accepted" if accepted else "rejected")
                strata = [stratum]
                if veto:
                    strata.append(("risk_veto",))
                new_strata = [label for label in strata if label not in seen]
                if affordable and new_strata:
                    row["strata"] = new_strata
                    row.update(
                        _sample_branches(
                            driver, view, board, actor, menu["ACCEPT_TRADE"], menu["REJECT_TRADE"]
                        )
                    )
                    seen.update(new_strata)
                incoming.append(row)
        if not any(root is legal for legal in view.legal_actions):
            raise ValueError("action outside the exact acting-player menu")
        result = driver.step(root)
        if result.terminated:
            return {
                "board": board,
                "arm": arm,
                "seat": focal,
                "winner": result.winner,
                "focal_final_vp": env.observe(focal).own_victory_points,
                "all_offers": driver.offers,
                "incoming": incoming,
            }
        if result.truncated:
            raise RuntimeError(f"source game truncated on board {board}, {arm}, seat {focal}")


def _board_job(args):
    board, out = args
    games = [_game(board, arm, seat) for arm in ARMS for seat in range(4)]
    _write(out / f"board-{board}.json", games)
    return games


def _term(offer):
    return tuple(offer["give"]), tuple(offer["receive"])


def _paired_differences(offer):
    return {
        key: tuple(
            int(accepted[key]) - int(rejected[key])
            for accepted, rejected in zip(offer["accept"], offer["reject"], strict=True)
        )
        for key in _OUTCOMES
    }


def _consistent_change(deltas):
    low, high = min(deltas), max(deltas)
    return (low >= 0 and high > 0) or (low < 0 and high <= 0)


def _coverage(cases):
    return {
        "cases": len(cases),
        "boards": sorted({case["board"] for case in cases}),
        "focal_seats": sorted({case["seat"] for case in cases}),
        "board_seats": sorted({(case["board"], case["seat"]) for case in cases}),
        "terms": sorted({_term(case) for case in cases}),
    }


def _summarize_arm(games):
    offers = [
        {"board": game["board"], "seat": game["seat"], **offer}
        for game in games
        for offer in game["incoming"]
    ]
    terms = Counter(_term(offer) for offer in offers)
    term_shapes = Counter(f"{sum(give)}:{sum(receive)}" for give, receive in map(_term, offers))
    accepted = [offer for offer in offers if offer["accepted"]]
    affordable = [offer for offer in offers if offer["affordable"]]
    sampled = [offer for offer in offers if "accept" in offer]
    causal = {
        "proposer_changed": [],
        "focal_changed": [],
        "consequential_accept": [],
        "harmful_veto": [],
    }
    for offer in sampled:
        deltas = _paired_differences(offer)
        proposer = any(_consistent_change(deltas[key]) for key in _OUTCOMES[:2])
        focal = any(_consistent_change(deltas[key]) for key in _OUTCOMES[2:])
        case = {
            key: offer[key]
            for key in ("board", "seat", "turn", "offer_id", "give", "receive", "accepted")
        }
        case["paired_differences"] = deltas
        if proposer:
            causal["proposer_changed"].append(case)
        if focal:
            causal["focal_changed"].append(case)
        if offer["accepted"] and (proposer or focal):
            causal["consequential_accept"].append(case)
        rival_helped = all(
            point > 0 or win > 0 for point, win in zip(*(deltas[key] for key in _OUTCOMES[:2]))
        )
        focal_helped = any(delta > 0 for key in _OUTCOMES[2:] for delta in deltas[key])
        if offer["risk_veto"] and rival_helped and not focal_helped:
            causal["harmful_veto"].append(case)
    return {
        "games": len(games),
        "focal_wins": sum(game["winner"] == game["seat"] for game in games),
        "focal_mean_vp": sum(game["focal_final_vp"] for game in games) / len(games),
        "all_offers": sum(game["all_offers"] for game in games),
        "incoming": _coverage(offers),
        "affordable": _coverage(affordable),
        "accepted": _coverage(accepted),
        "sampled": _coverage(sampled),
        "score_veto": _coverage([offer for offer in offers if offer["score_veto"]]),
        "risk_veto": _coverage([offer for offer in offers if offer["risk_veto"]]),
        "term_shapes": dict(term_shapes),
        "term_counts": [
            {"give": give, "receive": receive, "count": n}
            for (give, receive), n in terms.most_common()
        ],
        **{
            label: {"coverage": _coverage(cases), "effects": cases}
            for label, cases in causal.items()
        },
    }


def _summarize(boards):
    arms = {
        arm: _summarize_arm([game for block in boards for game in block if game["arm"] == arm])
        for arm in ARMS
    }
    base = arms["heuristic"]["consequential_accept"]["coverage"]
    rich = arms["recipe"]["consequential_accept"]["coverage"]
    intercept = arms["recipe"]["harmful_veto"]["coverage"]
    support = all(len(rich[key]) >= minimum for key, minimum in SUPPORT_GATE.items())
    support = support and len(rich["boards"]) > len(base["boards"])
    pilot = support and all(len(intercept[key]) >= minimum for key, minimum in PILOT_GATE.items())
    return {"arms": arms, "meaningful_support": support, "veto_pilot_gate": pilot}


def run(out, workers):
    out.mkdir(parents=True, exist_ok=False)
    repo = Path(__file__).resolve().parents[1]
    protocol = repo / "docs/experiments/catan-follow-up-wave-2026-12-02/OFFER-SUPPORT-PROTOCOL.md"
    sources = (
        Path(__file__).resolve(),
        repo / "tools/incoming_trade_study.py",
        protocol,
        *(
            repo / "src/colonist_rl" / name
            for name in (
                "incoming_trade_risk.py",
                "opponents.py",
                "planner/public_turn_planner.py",
                "simulator.py",
                "training.py",
            )
        ),
    )
    intent = {
        "boards": BOARDS,
        "arms": ARMS,
        "workers": workers,
        "paired_streams": CHANCE_DRAWS,
        "support_gate": SUPPORT_GATE,
        "pilot_gate": PILOT_GATE,
        "engine": corrected_game().backend_version,
        "topology_sha256": topology_shim_sha256(),
        "source": {
            str(path.relative_to(repo)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sources
        },
    }
    _write(out / "intent.json", intent)
    started = time.monotonic()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = []
        for board, games in zip(
            BOARDS, pool.map(_board_job, [(b, out) for b in BOARDS]), strict=True
        ):
            print(f"offer support resolved board {board}", flush=True)
            results.append(games)
    summary = _summarize(results)
    summary.update(intent=intent, elapsed_seconds=time.monotonic() - started)
    _write(out / "result.json", summary)
    print(json.dumps({key: value for key, value in summary.items() if key != "arms"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
