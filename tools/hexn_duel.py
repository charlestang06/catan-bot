"""Play fresh two-player games using a local HexN checkpoint and HexSet's paired rollouts."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

from tools.hexn_upstream import PROFILES, source_trees


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, default="current")
    parser.add_argument("--sources", type=Path, help="override the profile's pinned source cache")
    parser.add_argument("--checkpoint", type=Path, required=True, help="a locally trained .pt")
    parser.add_argument("--boards", type=int, default=1, help="games per side as first player")
    parser.add_argument("--seed", type=int, default=426121000)
    parser.add_argument("--worlds", type=int, default=64)
    parser.add_argument("--candidates", type=int, default=6)
    parser.add_argument("--horizon", type=int, default=8, help="playout turns before value read")
    parser.add_argument("--search", choices=("setup", "full"), default="setup")
    parser.add_argument("--journal", type=Path, required=True, help="full upstream game records")
    parser.add_argument("--resume", action="store_true", help="reuse games from a matching journal")
    parser.add_argument("--output", type=Path, required=True, help="compact JSON readout")
    args = parser.parse_args()
    if min(args.boards, args.worlds, args.horizon) < 1 or args.candidates < 2:
        parser.error("boards, worlds and horizon must be positive, with at least two candidates")
    if not args.checkpoint.is_file():
        parser.error(f"checkpoint does not exist: {args.checkpoint}")
    paths = [p.resolve() for p in (args.checkpoint, args.journal, args.output)]
    if len(set(paths)) != len(paths):
        parser.error("checkpoint, journal and output need distinct paths")

    # Run the same source used to train the checkpoint, using native torch inference.
    paper = args.profile == "paper"
    base = Path("runs/hexn-reproduction")
    sources = (args.sources or base / ("paper-upstream" if paper else "upstream")).resolve()
    pins = PROFILES[args.profile]
    source_trees(sources, fetch=False, pins=pins)
    sys.path[:0] = [str(sources / name) for name in pins]
    from hexn import netbot
    from hexset.arena import compete_lanes, lineup_from_names
    from hexset.clients.netbot import register_entrants
    from hexset.game import MAX_TURNS
    from hexset.rules import DUEL_VARIANT_GAME

    checkpoint = str(paths[0])
    if any(separator in checkpoint for separator in ("@", "|")):
        parser.error("checkpoint path contains a HexSet entrant-spec separator")
    register_entrants(netbot.load if paper else netbot.load_torch)
    network = f"network:{checkpoint}@0"
    rollout = (
        f"rollout:{checkpoint}@{args.worlds}:top={args.candidates}:horizon={args.horizon}:det=1"
    )
    if paper:
        # 1.33 always searches compound options where available. Its setup override
        # searches placements even when a positive prior would skip any other root.
        search = rollout + (":decisive=1e-9:setup=full" if args.search == "setup" else "")
    else:
        rollout += ":roots=moves"
        search = f"handoff:setup:{rollout}|{network}" if args.search == "setup" else rollout
    entrants = lineup_from_names([search, network])
    with args.checkpoint.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    # HexSet compares entrant names when it resumes a recorded board.
    identity = f"{digest}/{args.search}/{args.worlds}/{args.candidates}/{args.horizon}"
    if paper:
        identity = f"paper/{identity}"
    entrants = [
        replace(e, name=f"{side}/{identity}")
        for e, side in zip(entrants, ("search", "greedy"), strict=True)
    ]
    jobs = {i: (entrants, args.seed, i) for i in range(2 * args.boards)}
    args.journal.parent.mkdir(parents=True, exist_ok=True)
    games = compete_lanes(
        jobs,
        args.journal,
        lanes=1,
        workers=1,
        game_type=DUEL_VARIANT_GAME,
        board_mode="spiral",
        turn_cap=MAX_TURNS,
        resume=args.resume,
        **({} if paper else {"serve": None}),
    )
    rows = []
    for i in sorted(games):
        game = games[i]
        if not game.searches or game.searches[1] or game.cleared:
            raise ValueError(
                f"missing focal search, unexpected opposing search or trade in game {i}"
            )
        decisions = []
        phase_counts = {}
        for root in game.searches[0]:
            if not root["worlds"]:
                continue
            setup = root["phase"] in ("SETUP_SETTLEMENT", "SETUP_ROAD")
            if args.search == "setup" and not setup:
                raise ValueError(f"search outside setup in game {i}")
            if root["worlds"] != args.worlds or len(root["outcomes"]) != args.worlds:
                raise ValueError(f"wrong rollout budget in game {i}")
            chosen = root["candidates"].index(root["chosen"])
            if root["scores"][chosen] != max(root["scores"]):
                raise ValueError(f"search selected below the best mean in game {i}")
            phase_counts[root["phase"]] = phase_counts.get(root["phase"], 0) + 1
            if not setup:
                continue  # The journal retains the complete per-world outcome matrix.
            decisions.append(
                {
                    "phase": root["phase"],
                    "det_key": root["det_key"],
                    "candidates": root["actions"],
                    "mean_scores": root["scores"],
                    "chosen_column": chosen,
                    "playout_moves": root["row_steps"],
                }
            )
        if sum(d["phase"] == "SETUP_SETTLEMENT" for d in decisions) != 2:
            raise ValueError(f"incomplete focal opening in game {i}")
        rows.append(
            {
                "index": i,
                "board": game.board_index,
                "focal_seat": game.seating[0],
                "winner": {0: "search", 1: "greedy", None: None}[game.winner],
                "victory_points_search_greedy": game.points,
                "turns": game.turns,
                "searched_roots_by_phase": phase_counts,
                "opening_searches": decisions,
            }
        )
    with args.checkpoint.open("rb") as stream:
        if digest != hashlib.file_digest(stream, "sha256").hexdigest():
            raise ValueError("checkpoint changed during evaluation")
    result = {
        "method": "HexSet paired rollouts versus the same greedy HexN checkpoint",
        "search": args.search,
        "upstream_commits": pins,
        "checkpoint_sha256": digest,
        "seed": args.seed,
        "boards": args.boards,
        "worlds": args.worlds,
        "candidates": args.candidates,
        "horizon_turns": args.horizon,
        "board_mode": "spiral",
        "rules": asdict(DUEL_VARIANT_GAME.rules),
        "turn_cap": MAX_TURNS,
        "search_wins": sum(r["winner"] == "search" for r in rows),
        "greedy_wins": sum(r["winner"] == "greedy" for r in rows),
        "unresolved": sum(r["winner"] is None for r in rows),
        "games": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "games"}))


if __name__ == "__main__":
    main()
