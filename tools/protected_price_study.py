"""Confirm goal-directed, priced, and finish-protected priced proposals on frozen assignments."""

import argparse
import gzip
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from functools import partial
from itertools import permutations, product
from pathlib import Path
from time import perf_counter

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.incoming_trade_risk import (
    IncomingTradeRiskPolicy,
    affordable_build_points,
    hand_after_trade,
    point_build_options,
)
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.goal_trade import GoalTradePlannerPolicy
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.planner.priced_trade import (
    propose_priced_trade,
    protected_priced_trade_decision,
    recipes,
    recipient_incentive,
)
from colonist_rl.race_action_effects import _key
from colonist_rl.trades import validate_trade_offer
from tools.catan_wave_mixed_study import PortfolioOpponent
from tools.joint_strategy_match import ChanceTape, new_match

DIRECTORY = Path("docs/experiments/protected-price-confirmation")
BUILDS = {"BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"}
HARD_ORDERS = tuple(permutations(("planner", "finish", "expansion")))
TRADE_PROMPTS = {"PLAY_TURN", "TURN"}


def response(view, behavior):
    offer = view.context.offer
    options = point_build_options(view, view.player_id)
    after = hand_after_trade(view.hand, offer.receive, offer.give)
    before_points = affordable_build_points(view.hand, options)
    after_points = affordable_build_points(after, options)
    incentive = None
    accepted = any(a.kind == "ACCEPT_TRADE" for a in view.legal_actions)
    if accepted:
        player = next(p for p in view.players if p.player_id == view.player_id)
        incentive = recipient_incentive(
            view.hand, after, recipes(view, player, options), before_points, after_points
        )
        accepted = behavior == "payable" or incentive > 1e-9
    if behavior == "guarded":
        # Use the shipped production heuristic plus the public leader/finish
        # veto. Neither uses the priced selector's willingness formula.
        baseline = HeuristicPolicy(0).act(view)
        choice = IncomingTradeRiskPolicy(response="risk").respond(view, baseline)
    else:
        kind = "ACCEPT_TRADE" if accepted else "REJECT_TRADE"
        choice = next(a for a in view.legal_actions if a.kind == kind)
    return (
        choice,
        after_points - before_points,
        incentive,
    )


def timed(func, view):
    start = perf_counter()
    result = func(view)
    return result, 1000 * (perf_counter() - start)


def play(task):
    board, seat, lineup, arm, domain = task
    table, behavior = lineup.split("-")
    driver = new_match(board, seat, "heuristics")
    if table == "hard":
        order = HARD_ORDERS[(4 * board + seat) % len(HARD_ORDERS)]
        for offset, role in enumerate(order, start=1):
            driver.policies[(seat + offset) % 4] = (
                PlannerPolicy() if role == "planner" else PortfolioOpponent(role)
            )
    elif table == "peer":
        order = ("planner",) * 3
        for opponent in driver.policies:
            driver.policies[opponent] = PlannerPolicy()
    else:
        raise ValueError(f"unknown opponent table {table}")
    chance = _key(board, domain, seat)
    tape = ChanceTape(chance, driver, reuse_observations=True)
    actor = GoalTradePlannerPolicy() if arm == "goal" else PlannerPolicy()
    protect = partial(protected_priced_trade_decision, finisher=actor._finisher)
    events, latency, proposal_latency = [], [], []
    shadow_ms, vetoes = [], []
    trace = []
    attempted = set()
    last_trade = None
    result = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        player, ctx = view.player_id, view.context
        turn = ctx.turn_number
        focal = player == seat
        if (
            ctx.kind in TRADE_PROMPTS
            and ctx.has_rolled
            and ctx.turn_owner == player
            and not ctx.free_roads
            and turn not in attempted
        ):
            attempted.add(turn)
            if focal and arm == "protected":
                # Alternate call order to balance shared cache warming. The old proposer
                # is independently measured and checked at every protected focal root.
                old_first = (len(proposal_latency) + board + seat) % 2 == 0
                if old_first:
                    old_offer, old_ms = timed(propose_priced_trade, view)
                decision, elapsed = timed(protect, view)
                if not old_first:
                    old_offer, old_ms = timed(propose_priced_trade, view)
                if (decision.blocked_offer or decision.offer) != old_offer:
                    raise ValueError("protected selector changed the frozen price terms")
                offer = decision.offer
                if decision.blocked_offer is not None:
                    if offer is not None or not decision.winning_route:
                        raise ValueError("invalid finish veto")
                    vetoes.append(
                        {
                            "turn": turn,
                            "version": ctx.version,
                            "old_offer": asdict(old_offer),
                            "route": [asdict(a) for a in decision.winning_route],
                        }
                    )
                proposal_latency.append(elapsed)
                shadow_ms.append(old_ms)
            elif focal:
                selector = actor.propose if arm == "goal" else propose_priced_trade
                offer, elapsed = timed(selector, view)
                proposal_latency.append(elapsed)
            else:
                # Separate proposal randomness from the opponent's action RNG.
                offer = HeuristicPolicy(_key(chance, 3, turn)).propose(view)
            if offer is not None:
                if not validate_trade_offer(offer, view, ctx):
                    raise ValueError("invalid proposal")
                last_trade = {
                    "turn": turn,
                    "version": ctx.version,
                    "trade": asdict(offer),
                    "proposer_builds": [],
                    "recipient_next_turn_builds": [],
                }
                events.append(last_trade)
                driver.env.offer_trade(replace(offer, offer_id=f"match-{ctx.version}"))
                driver.env.observe(seat)
                view = driver.view
                player = view.player_id
                focal = player == seat
        start = perf_counter()
        if view.context.kind == "TRADE_RESPONSE":
            action, new_points, incentive = response(view, behavior)
            last_trade.update(
                accepted=action.kind == "ACCEPT_TRADE",
                recipient_point_delta=new_points if incentive is not None else None,
                recipient_incentive=incentive,
            )
        else:
            policy = actor if focal else driver.policies[player]
            action = policy.act(view)
        if focal:
            latency.append(1000 * (perf_counter() - start))
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("expected an exact legal action")
        trace.append((view.context.version, player, asdict(action)))
        if action.kind in BUILDS:
            for event in reversed(events):
                if event["turn"] < turn - 3:
                    break
                trade = event["trade"]
                if not event["accepted"]:
                    continue
                if event["turn"] == turn and trade["proposer"] == player:
                    event["proposer_builds"].append(action.kind)
                if event["turn"] < turn and trade["recipient"] == player:
                    event["recipient_next_turn_builds"].append(action.kind)
        result = tape.step(driver, view, action)
    if not result.terminated or result.truncated or result.winner is None:
        raise ValueError(f"unresolved game {task}")
    return {
        "old_shadow_ms": shadow_ms,
        "vetoes": vetoes,
        "board": board,
        "seat": seat,
        "lineup": lineup,
        "arm": arm,
        "chance": chance,
        "clockwise_opponents": order,
        "winner": result.winner,
        "winning_turn": turn,
        "won": result.winner == seat,
        "rolls": tape.rolls,
        "events": events,
        "trace": trace,
        "action_ms": latency,
        "proposal_ms": proposal_latency,
    }


def run_block(job):
    board, seat, lineup, domain, smoke, out = job
    filename = out / f"{board}-{seat}-{lineup}.jsonl.gz"
    if filename.exists():
        return
    common = (board, seat, lineup)
    goal = play((*common, "goal", domain))
    protected = play((*common, "protected", domain))
    shadow = protected.pop("old_shadow_ms")
    goal.pop("old_shadow_ms")
    if smoke or protected["vetoes"]:
        priced = play((*common, "priced", domain))
        priced.pop("old_shadow_ms")
        if not protected["vetoes"] and any(
            priced[key] != protected[key] for key in ("trace", "events", "rolls", "winner")
        ):
            raise ValueError(f"independent replay diverged at {common}")
        shared = False
    else:
        priced = {**protected, "arm": "priced", "proposal_ms": shadow}
        shared = True
    rows = goal, priced, protected
    for rolls in zip(*(r["rolls"] for r in rows)):
        if any(roll != rolls[0] for roll in rolls):
            raise ValueError(f"chance mismatch at {common}")
    if protected["vetoes"]:
        first = protected["vetoes"][0]
        original = next((e for e in priced["events"] if e["version"] == first["version"]), None)
        if original is None or original["trade"] != first["old_offer"]:
            raise ValueError(f"first blocked offer disagrees with independent old history {common}")
    pending = filename.with_suffix(".pending")
    with gzip.open(pending, "wt", compresslevel=4) as stream:
        for row in rows:
            row["priced_trajectory_shared"] = shared and row["arm"] in ("priced", "protected")
            stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
    pending.replace(filename)


def source_hashes(protocol_path):
    inputs = [
        *Path("src").rglob("*.py"),
        Path("uv.lock"),
        protocol_path,
        Path(__file__).resolve(),
        Path("tools/turn_win_study.py"),
        Path("tools/joint_strategy_match.py"),
        Path("tools/catan_wave_mixed_study.py"),
    ]
    inputs.extend(
        Path(module.__file__)
        for module in sys.modules.values()
        if getattr(module, "__file__", None)
        and getattr(module, "__name__", "").startswith("tools.")
    )
    root = Path.cwd().resolve()
    paths = sorted({path.resolve().relative_to(root) for path in inputs})
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("smoke", "panel"))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    protocol_path = DIRECTORY / "protocol.json"
    protocol = json.loads(protocol_path.read_text())
    smoke = args.role == "smoke"
    seats = protocol["smoke_seats" if smoke else "seats"]
    directory = args.out.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    jobs = [
        (board, seat, lineup, protocol["chance_domain"], smoke, directory)
        for board, seat, lineup in product(protocol[args.role], seats, protocol["lineups"])
    ]
    identity = {
        "base": protocol["base"],
        "original_study": protocol["original_study"],
        "engine": verify_engine_installation(),
        "role": args.role,
        "python": sys.version,
        "source_sha256": source_hashes(protocol_path),
    }
    manifest = directory / "identity.json"
    if manifest.exists():
        if json.loads(manifest.read_text()) != identity:
            raise ValueError("source, runtime, or protocol differs from an existing run")
    else:
        manifest.write_text(json.dumps(identity, indent=2) + "\n")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for count, _ in enumerate(pool.map(run_block, jobs), start=1):
            if count % 16 == 0 or count == len(jobs):
                print(f"{count}/{len(jobs)} matched triples resolved", flush=True)
    if source_hashes(protocol_path) != identity["source_sha256"]:
        raise ValueError("source changed during execution")


if __name__ == "__main__":
    main()
