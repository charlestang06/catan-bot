"""Replay the pre-promotion dynamic V9 control through the production evaluator."""

import argparse
import hashlib
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.v9_matches import V9MatchDriver

CONTROL = "v9-dynamic-control"
GAMES = (
    (497620433, ("v9", "v9", "v9")),
    (948302101, ("v9", "heuristic", "greedy_no_trade")),
)


def digest(records):
    data = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def replay(seed, opponents, *, candidate=CONTROL, observe=None):
    games = []
    actions = []
    step = V9MatchDriver.step

    def record(driver, action, **kwargs):
        view = driver.view
        offer = view.context.offer
        actions.append(
            (
                view.context.turn_number,
                view.player_id,
                asdict(action),
                asdict(offer) if offer is not None else None,
            )
        )
        market_count = len(driver.market.history)
        result = step(driver, action, **kwargs)
        if observe is not None:
            observe(driver, view, action, result, market_count)
        if result.terminated:
            events = [asdict(event) for event in driver.market.history]
            games.append(
                {
                    "seed": seed,
                    "focal_seat": driver.learner,
                    "opponents": list(opponents),
                    "winner": result.winner,
                    "points": [driver.env.observe(i).own_victory_points for i in range(4)],
                    "actions": len(actions),
                    "actions_sha256": digest(actions),
                    "posted_quotes": sum(event["kind"] == "posted" for event in events),
                    "completed_market_trades": sum(event["kind"] == "settled" for event in events),
                    "market_events_sha256": digest(events),
                }
            )
            actions.clear()
        return result

    with patch.object(V9MatchDriver, "step", record):
        result = evaluate_blocks(
            board_seeds=[seed],
            candidate=candidate,
            baseline=CONTROL,
            opponent_lineup=tuple(CONTROL if name == "v9" else name for name in opponents),
        )
    if result["truncations"] or [g["focal_seat"] for g in games] != list(range(4)):
        raise ValueError("expected four terminal games in focal seat order")
    if observe is not None:
        for game in games:
            game["candidate_identity"] = result["candidate_identity"]
            game["opponent_identities"] = result["opponent_lineup_identities"]
    return games


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the parent traces")
    args = parser.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "917406":
        parser.error("set PYTHONHASHSEED=917406 before starting Python")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    records = [game for seed, lineup in GAMES for game in replay(seed, lineup)]
    if args.check:
        expected = json.loads((HERE / "parent-traces.json").read_text())
        if records != expected:
            raise SystemExit("the historical control differs from the pre-promotion dynamic V9")
        print(f"Verified {len(records)} historical control games and all action and market hashes")
    else:
        print(json.dumps(records, indent=2))
