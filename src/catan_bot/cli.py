"""Small command-line entry points; all training artifacts stay local."""

from __future__ import annotations

import argparse
import copy
import json
import random
import time
from pathlib import Path

from .adapters.compact256_runtime import COMPACT256_SELECTORS
from .adapters.lanzenbrecher import LANZENBRECHER
from .native_opponents import NATIVE_IDS
from .neural_policy_id import POLICY_ID
from .planner.trade_timing import TRADE_TIMINGS
from .planner.v9_presets import DYNAMIC_V9_BASES, HUMAN_PROXY, V9_PLAYERS, V9_PRESETS


def _positive(value):
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return result


def parser():
    root = argparse.ArgumentParser(description="Local Catan simulation and recurrent PPO")
    commands = root.add_subparsers(dest="command", required=True)
    compact = commands.add_parser(
        "v12", aliases=list(COMPACT256_SELECTORS[1:]),
        help="verify, assemble or run the external native Compact256 Open Seat worker",
    )
    compact_modes = compact.add_mutually_exclusive_group()
    compact_modes.add_argument("--verify", action="store_true", help="verify package identity")
    compact_modes.add_argument(
        "--assemble", metavar="LOCAL_FILES", type=Path,
        help="assemble the pinned package from authorized files in dotnet/, worker/ and weights/",
    )
    board = commands.add_parser("board", help="inspect variable board specifications")
    board.add_argument("--players", type=int, choices=(4, 6), default=4)
    board.add_argument("--seed", type=int, default=0)
    capture = commands.add_parser("capture", help="read a verified annotated screenshot offline")
    capture.add_argument("--annotation", type=Path, required=True)
    capture.add_argument("--screenshot", type=Path, required=True)
    capture.add_argument("--output", type=Path)
    colonist = commands.add_parser(
        "colonist-review", help="evaluate a verified position from a completed Colonist game"
    )
    colonist.add_argument("--annotation", type=Path, required=True)
    colonist.add_argument("--screenshot", type=Path, required=True)
    colonist.add_argument("--policy", choices=("v8", "v9"), default="v9")
    export = commands.add_parser("export", help="export a simulator player observation as JSON")
    export.add_argument("--seed", type=int, default=0)
    export.add_argument("--output", type=Path, required=True)
    quote = commands.add_parser(
        "price-wait", help="price settling an exact site versus buying a card"
    )
    quote.add_argument("--observation", type=Path, required=True, help="player observation JSON")
    quote.add_argument("--site", type=int, required=True, help="settlement vertex in the legal menu")
    train = commands.add_parser(
        "train", help="train PPO, optionally imitating heuristic moves first"
    )
    train.add_argument("--updates", type=_positive, default=10)
    train.add_argument("--rollout", type=_positive, default=64)
    train.add_argument("--epochs", type=_positive, default=4)
    train.add_argument("--hidden-size", type=_positive, default=64)
    train.add_argument("--warmstart-decisions", type=int, default=256)
    train.add_argument("--seed", type=int, default=0)
    train.add_argument("--checkpoint", type=Path, default=Path("checkpoints/latest.pt"))
    train.add_argument("--resume", type=Path)
    train.add_argument("--opponent-checkpoint", type=Path, action="append", default=[])
    train.add_argument(
        "--historical-opponents",
        action="store_true",
        help="add frozen snapshots to the opponent pool after each update",
    )
    train.add_argument("--max-game-steps", type=_positive, default=20000)
    simulator_opponents = (
        *V9_PLAYERS, *COMPACT256_SELECTORS, "random", "heuristic", "greedy_no_trade",
        LANZENBRECHER, *NATIVE_IDS,
    )
    for name in ("simulate", "evaluate"):
        command = commands.add_parser(name, help="run seat-rotated held-out games")
        command.add_argument("--games", type=_positive, default=16)
        command.add_argument("--seed", type=int, default=100000)
        command.add_argument(
            "--baseline",
            choices=simulator_opponents,
            help="opponents default to the same dynamic preset, or heuristic for other candidates",
        )
        command.add_argument(
            "--candidate",
            choices=(
                *V9_PLAYERS, *COMPACT256_SELECTORS, "v8", "planner", "heuristic",
                "random", "greedy_no_trade", POLICY_ID,
            ),
            help=(
                "v9 uses whole-hand discard valuation, robber forecasting, neural spending and "
                "replies, and dynamic outgoing trades. v9-discard-heuristic selects the "
                "previous discard policy. v9-dynamic-control and v9-direct-price use classic V9 "
                "with direct pricing, and v9-negotiated uses classic V9 with negotiated pricing. "
                "v9-directed, v9-robber, v9-neural-value, and v9-robber-neural-value "
                "make single-recipient offers. "
                "v12 selects native fair Compact256. v8 and planner select the earlier planner. "
                f"{POLICY_ID} loads the experimental neural policy and its external prior."
            ),
        )
        command.add_argument(
            "--opponent-lineup",
            nargs=3,
            choices=(*simulator_opponents, HUMAN_PROXY),
        )
        command.add_argument(
            "--wall-seconds",
            type=float,
            help="whole-run budget; native opponents require this and an external worker hard cap",
        )
        command.add_argument(
            "--planner-trades",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="priced domestic offers (on by default for the planner with public opponents)",
        )
        command.add_argument(
            "--rival-purchases", action="store_true",
            help="compare rival purchases when planning settlements, roads and domestic trades",
        )
        command.add_argument("--bank-settlement", choices=("off", "selective", "forced"),
                             default="off", help="experimental contested settlement funding")
        command.add_argument(
            "--planner-trade-timing",
            choices=TRADE_TIMINGS,
            default="single",
            help="when the focal planner may reconsider a priced domestic offer",
        )
        command.add_argument(
            "--planner-pricing",
            choices=("protected", "learned"),
            help="choose trade pricing (default v8 also prices roads and development cards)",
        )
        command.add_argument(
            "--waiting-cost", action="store_true",
            help="price a development card against immediately settling its competing site",
        )
        command.add_argument(
            "--fourth-seat-road-grant", action=argparse.BooleanOptionalAction, default=None,
            help="order the fourth seat's two starting sites to collect wood and brick",
        )
        command.add_argument("--max-game-steps", type=_positive, default=20000)
        command.add_argument("--output", type=Path)
        if name == "evaluate":
            command.add_argument("--checkpoint", type=Path)
            command.add_argument("--compare-rejection", action="store_true")
    experiment = commands.add_parser("experiment", help="run a bounded reproducible learning pilot")
    experiment.add_argument("--output", type=Path, required=True)
    experiment.add_argument("--decisions", type=_positive, default=2500)
    experiment.add_argument("--epochs", type=_positive, default=2)
    experiment.add_argument("--hidden-size", type=_positive, default=32)
    experiment.add_argument("--wall-seconds", type=float, default=900)
    return root


def main(argv=None):
    command_parser = parser()
    args = command_parser.parse_args(argv)
    if args.command in COMPACT256_SELECTORS:
        from .adapters.compact256_runtime import command

        try:
            command(args.verify, args.assemble)
        except (ValueError, OSError) as error:
            command_parser.error(str(error))
        return 0
    if args.command == "colonist-review":
        from dataclasses import asdict

        from .adapters.capture import read_capture
        from .adapters.colonist.review import review_decision
        from .adapters.errors import PerceptionError

        try:
            capture = read_capture(args.annotation, args.screenshot)
        except (OSError, ValueError, KeyError, TypeError) as error:
            command_parser.error(f"could not read the review capture ({error})")
        if args.policy == "v8":
            from .planner.policy import PlannerPolicy

            policy = PlannerPolicy()
        else:
            from .planner.v9 import V9Policy

            policy = V9Policy()
        try:
            action = review_decision(capture, policy.act)
        except PerceptionError as error:
            command_parser.error(str(error))
        view = capture.observation
        result = {
            "policy": args.policy,
            "policy_identity": policy.identity,
            "screenshot_sha256": capture.screenshot_sha256,
            "observation_version": view.context.version,
            "player_id": view.player_id,
            "phase": view.context.kind,
            "action": asdict(action),
        }
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    if args.command in ("simulate", "evaluate"):
        if args.candidate is None:
            args.candidate = "heuristic" if getattr(args, "checkpoint", None) else "v10"
        elif args.candidate == "v8":
            args.candidate = "planner"
        if args.baseline is None:
            args.baseline = args.candidate if args.candidate in DYNAMIC_V9_BASES else "heuristic"
    if (
        args.command == "evaluate"
        and args.candidate in ("planner", POLICY_ID, *V9_PLAYERS, *COMPACT256_SELECTORS)
        and args.checkpoint
    ):
        command_parser.error(f"--candidate {args.candidate} cannot be combined with --checkpoint")
    if getattr(args, "rival_purchases", False) and args.candidate != "planner":
        command_parser.error("--rival-purchases requires --candidate planner")
    if getattr(args, "bank_settlement", "off") != "off" and args.candidate != "planner":
        command_parser.error("--bank-settlement requires --candidate planner")
    if getattr(args, "waiting_cost", False) and args.candidate != "planner":
        command_parser.error("--waiting-cost requires --candidate planner")
    grant = getattr(args, "fourth_seat_road_grant", None)
    if grant is not None and (args.candidate in V9_PRESETS or (grant and args.candidate != "planner")):
        command_parser.error("--fourth-seat-road-grant requires --candidate planner")
    if getattr(args, "planner_trades", False) and (
        args.candidate not in ("planner", POLICY_ID, *V9_PLAYERS, *COMPACT256_SELECTORS)
        or any(name in NATIVE_IDS for name in (args.opponent_lineup or (args.baseline,)))
    ):
        command_parser.error("--planner-trades requires a planner candidate and public opponents")
    if (
        getattr(args, "planner_trade_timing", "single") != "single"
        or getattr(args, "planner_pricing", None) == "learned"
    ) and (
        args.candidate != "planner"
        or args.planner_trades is False
        or any(name in NATIVE_IDS for name in (args.opponent_lineup or (args.baseline,)))
    ):
        command_parser.error("custom pricing or trade timing requires enabled focal planner offers")
    if (
        getattr(args, "candidate", None) in V9_PLAYERS
        and getattr(args, "planner_pricing", None) is not None
    ):
        command_parser.error("--planner-pricing requires --candidate planner")
    if args.command == "evaluate" and args.compare_rejection and not args.checkpoint:
        command_parser.error("--compare-rejection requires --checkpoint")
    if args.command == "evaluate" and args.compare_rejection and any(
        name in COMPACT256_SELECTORS for name in (args.opponent_lineup or (args.baseline,))
    ):
        command_parser.error("--compare-rejection is unavailable at a V12 market table")
    if args.command == "experiment":
        from .experiments import run_experiment

        result = run_experiment(
            args.output,
            decisions=args.decisions,
            epochs=args.epochs,
            hidden_size=args.hidden_size,
            wall_seconds=args.wall_seconds,
        )
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    if args.command == "price-wait":
        from dataclasses import asdict

        from .adapters.observation_io import view_from_dict
        from .planner.waiting_cost import price_waiting_cost

        try:
            record = json.loads(args.observation.read_text())
            if isinstance(record, dict) and "format" not in record:
                record = record.get("observation", record.get("before", record))
                if isinstance(record, dict) and "board" in record and "context" in record:
                    record = {
                        "format": "colonist-rl.observation", "version": 1, "observation": record,
                    }
            view = view_from_dict(record)
        except (OSError, ValueError) as error:
            command_parser.error(f"cannot read player observation: {error}")
        price = price_waiting_cost(view, args.site)
        if price is None:
            if not any(
                a.kind == "BUILD_SETTLEMENT" and a.target == args.site for a in view.legal_actions
            ):
                reason = f"Vertex {args.site} is absent from the legal settlement menu."
            elif not any(a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions):
                reason = "The current menu has no legal development card purchase."
            else:
                reason = (
                    "Pricing requires a standard four-player post-roll decision, "
                    "a funded hand and consistent public supply."
                )
            result = {"status": "unavailable", "target": args.site, "reason": reason}
            print(json.dumps(result, indent=2))
            return 1
        print(json.dumps(asdict(price), indent=2, allow_nan=False))
        return 0
    if args.command in ("capture", "export"):
        from .perception import observation_to_dict, read_capture

        if args.command == "capture":
            view = read_capture(args.annotation, args.screenshot).observation
        else:
            from .simulator import FourPlayerGame

            view = FourPlayerGame().reset(args.seed)
        rendered = json.dumps(observation_to_dict(view), indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n")
        else:
            print(rendered)
        return 0
    if args.command == "board":
        from .board import BoardSpec, RulesConfig

        board = (
            BoardSpec.standard(args.seed) if args.players == 4 else BoardSpec.extended(args.seed)
        )
        rules = RulesConfig.standard() if args.players == 4 else RulesConfig.extended()
        print(
            json.dumps(
                {
                    "players": args.players,
                    "tiles": len(board.tiles),
                    "vertices": len(board.vertices),
                    "edges": len(board.edges),
                    "ports": len(board.ports),
                    "special_build": rules.special_build,
                    "simulation_available": args.players == 4,
                },
                indent=2,
            )
        )
        return 0
    import torch

    from .training import (
        PPOConfig,
        RolloutCollector,
        evaluate,
        imitation_warmstart,
        load_checkpoint,
        ppo_update,
        save_checkpoint,
    )

    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    if args.command == "train":
        from .policy import GraphPolicy

        if args.warmstart_decisions < 0:
            raise ValueError("warmstart decisions cannot be negative")
        state = None
        if args.resume:
            policy, state = load_checkpoint(args.resume)
        else:
            policy = GraphPolicy(args.hidden_size)
            if args.warmstart_decisions:
                print(
                    json.dumps(
                        {
                            "warmstart": imitation_warmstart(
                                policy, decisions=args.warmstart_decisions, seed=args.seed
                            )
                        }
                    ),
                    flush=True,
                )
        config = PPOConfig(epochs=args.epochs)
        optimizer = torch.optim.Adam(policy.parameters(), lr=config.learning_rate)
        if state and state.get("optimizer_state"):
            optimizer.load_state_dict(state["optimizer_state"])
        steps = state["steps"] if state else 0
        rng_before_history = torch.get_rng_state(), random.getstate()
        history = [
            load_checkpoint(path)[0].eval().requires_grad_(False)
            for path in args.opponent_checkpoint
        ]
        torch.set_rng_state(rng_before_history[0])
        random.setstate(rng_before_history[1])
        collector = RolloutCollector(
            policy,
            seed=args.seed + steps,
            max_game_steps=args.max_game_steps,
            historical_policies=tuple(history),
        )
        start = time.monotonic()
        for update in range(args.updates):
            rollout = collector.collect(args.rollout)
            metrics = ppo_update(policy, optimizer, rollout, config)
            steps += len(rollout)
            if args.historical_opponents:
                history.append(copy.deepcopy(policy).eval().requires_grad_(False))
                history = history[-3:]
                collector.historical = tuple(history)
            metadata = {
                "seed": args.seed,
                "discount": 1.0,
                "vp_shaping_scale": 0.2,
                "warmstart_decisions": 0 if args.resume else args.warmstart_decisions,
                "incoming_trades_only": True,
                "resume_starts_fresh_match": True,
            }
            save_checkpoint(args.checkpoint, policy, optimizer, steps=steps, metadata=metadata)
            print(
                json.dumps(
                    {
                        "update": update + 1,
                        "learner_decisions": steps,
                        "episodes": collector.episodes,
                        "truncated": collector.truncated,
                        "trade_responses": collector.trade_responses,
                        "seconds": time.monotonic() - start,
                        **metrics,
                    }
                ),
                flush=True,
            )
        return 0
    policy = None
    if args.command == "evaluate" and args.checkpoint:
        policy = load_checkpoint(args.checkpoint)[0].eval()
    torch.manual_seed(args.seed)
    kwargs = {
        "games": args.games,
        "seed": args.seed,
        "baseline": args.baseline,
        "max_game_steps": args.max_game_steps,
        "candidate": args.candidate,
        "planner_trades": args.planner_trades,
        "rival_purchases": args.rival_purchases,
        "bank_settlement": args.bank_settlement,
        "planner_trade_timing": args.planner_trade_timing,
        "planner_pricing": args.planner_pricing,
        "waiting_cost": args.waiting_cost,
        "fourth_seat_road_grant": args.fourth_seat_road_grant,
        "opponent_lineup": args.opponent_lineup,
        "deadline": time.monotonic() + args.wall_seconds if args.wall_seconds is not None else None,
    }
    try:
        result = evaluate(policy, **kwargs)
    except (OSError, ValueError) as error:
        lineup = args.opponent_lineup or (args.baseline,)
        if (
            args.candidate in COMPACT256_SELECTORS
            or any(name in COMPACT256_SELECTORS for name in lineup)
        ):
            command_parser.error(str(error))
        raise
    if args.command == "evaluate" and args.compare_rejection:
        torch.manual_seed(args.seed)
        result = {
            "learned_response": result,
            "always_reject": evaluate(policy, reject_trades=True, **kwargs),
        }
    rendered = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n")
    print(rendered)
    return 0
