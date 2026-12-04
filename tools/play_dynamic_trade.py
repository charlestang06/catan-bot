"""Play full simulator games with a dynamic trader in the indicated seat.

Example from the repository root
    .venv/bin/python tools/play_dynamic_trade.py --opponents dynamic --settlement first-accept
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROFILES = {"first-accept": "first_accept", "proposer-selects": "proposer_selects"}
NAMES = {
    "dynamic": "V9 dynamic trader",
    "v9-direct-price": "V9 direct-price trader",
    "v9-negotiated": "V9 negotiated-price trader",
    "stock": "released V9",
    "strict": "strict planner",
    "permissive": "permissive planner",
    "tournament": "tournament-trained planner",
}


def parse_args():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--games", type=int, default=1, help="number of consecutive boards")
    parser.add_argument("--seed", type=int, default=497720000, help="first board seed")
    parser.add_argument(
        "--pricing", choices=("direct", "negotiated"),
        help="select classic V9 and its offer pricing for each dynamic seat (default follows V9)",
    )
    parser.add_argument(
        "--seat", type=int, choices=range(1, 5), default=1, help="dynamic trader's seat"
    )
    parser.add_argument(
        "--opponents",
        choices=("v9", "dynamic", "tournament", "mixed"),
        default="dynamic",
        help="the default gives all four seats dynamic trading",
    )
    parser.add_argument(
        "--settlement",
        choices=PROFILES,
        default="proposer-selects",
        help="first acceptance pays immediately, or the owner selects a willing partner",
    )
    args = parser.parse_args()
    if args.games < 1 or args.seed < 0:
        parser.error("--games must be positive and --seed must be nonnegative")
    return args


def play(args):
    import torch

    from colonist_rl.dynamic_play import OPPONENT_FIELDS, play_market_game

    torch.set_num_threads(1)
    focal = args.seat - 1
    roster = ["dynamic"] * 4
    for offset, role in enumerate(OPPONENT_FIELDS[args.opponents], start=1):
        roster[(focal + offset) % 4] = role
    if args.pricing:
        preset = "v9-direct-price" if args.pricing == "direct" else "v9-negotiated"
        roster = [preset if role == "dynamic" else role for role in roster]
    print(f"Seats 1–4 in order are {', '.join(NAMES[name] for name in roster)}.", flush=True)
    print(f"Using {args.settlement} settlement.", flush=True)
    complete = True
    for i in range(args.games):
        board = args.seed + i
        result = play_market_game(
            board, roster=roster, chance_seed=board * 4 + focal, profile=PROFILES[args.settlement]
        )
        winner = result["winner"]
        if winner is None:
            complete = False
            outcome = "stopped at the 4,000-step simulator limit"
        else:
            outcome = f"seat {winner + 1} ({NAMES[roster[winner]]}) won"
        print(f"On board {board}, {outcome}. Scores in seat order were {result['points']}.")
        for j, metrics in enumerate(result["seats"], start=1):
            print(
                f"  Seat {j} made {metrics.get('offers', 0)} offers, including "
                f"{metrics.get('multi_recipient', 0)} to multiple players and "
                f"{metrics.get('followups', 0)} follow-ups. It closed "
                f"{metrics.get('deals', 0)} outgoing deals and made "
                f"{metrics.get('purchases_after_deal', 0)} purchases immediately after a deal. "
                f"Turns with multiple outgoing deals totaled {metrics.get('multi_deal_turns', 0)}."
            )
        sys.stdout.flush()
    return 0 if complete else 1


def main():
    args = parse_args()
    # Python fixes its hash seed on startup. Match the archived board and game trajectory.
    if os.environ.get("PYTHONHASHSEED") != "917406":
        env = {
            **os.environ,
            "PYTHONHASHSEED": "917406",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
        }
        return subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]], env=env, check=False
        ).returncode
    return play(args)


if __name__ == "__main__":
    raise SystemExit(main())
