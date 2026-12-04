"""Compare the human-trained seat with a V8 seat against three fixed V8 opponents."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from colonist_rl.incoming_trade_risk import protect_against_winning_trade
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
DOMAIN = 926381
N_BOARDS = 32


def play(seed, seat, *, trained):
    driver = new_match(seed, seat, "heuristics")
    actors = [
        HumanTournamentPolicy() if trained and i == seat else PlannerPolicy(hidden_vp_timing=True)
        for i in range(4)
    ]
    tape = ChanceTape(_key(seed, DOMAIN, seat), driver, reuse_observations=True)
    deck = tuple(driver.env.game.state.development_listdeck)
    board = driver.view.board
    last = None
    offers = accepted = 0
    for step in range(7000):
        view = driver.view
        ctx = view.context
        if (
            ctx.kind == "PLAY_TURN"
            and ctx.has_rolled
            and not ctx.free_roads
            and ctx.turn_number != last
        ):
            last = ctx.turn_number
            offer = actors[view.player_id].propose(view)
            if offer is not None:
                offers += 1
                view = driver.env.offer_trade(offer)
        move = protect_against_winning_trade(view, actors[view.player_id].act(view))
        accepted += int(move.kind == "ACCEPT_TRADE")
        result = tape.step(driver, view, move)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner in range(4)
            return (
                {
                    "winner": result.winner,
                    "focal_score": driver.env.observe(seat).own_victory_points,
                    "turn": ctx.turn_number,
                    "actions": step + 1,
                    "offers": offers,
                    "accepted": accepted,
                },
                board,
                deck,
                tape.rolls,
            )
    raise RuntimeError(f"Game did not resolve on seed {seed}")


def pair(index):
    seed, seat = DOMAIN * 1000 + index, index % 4
    ordinary, board, deck, rolls = play(seed, seat, trained=False)
    trained, board2, deck2, rolls2 = play(seed, seat, trained=True)
    assert board == board2 and deck == deck2 and all(a == b for a, b in zip(rolls, rolls2))
    return {
        "seed": seed,
        "seat": seat,
        "matched_rolls": min(len(rolls), len(rolls2)),
        "v8": ordinary,
        "human_trained": trained,
    }


def summarize(rows):
    wins = np.array(
        [[r[arm]["winner"] == r["seat"] for arm in ("v8", "human_trained")] for r in rows],
        dtype=int,
    )
    delta = wins[:, 1] - wins[:, 0]
    rng = np.random.default_rng(918151)
    sample = np.column_stack(
        [rng.choice(delta[s::4], (20000, len(rows) // 4)).mean(axis=1) for s in range(4)]
    )
    return {
        "boards": len(rows),
        "v8_focal_wins": int(wins[:, 0].sum()),
        "human_trained_focal_wins": int(wins[:, 1].sum()),
        "gains": int((delta > 0).sum()),
        "losses": int((delta < 0).sum()),
        "paired_win_rate_difference": float(delta.mean()),
        "paired_95_board_bootstrap_stratified_by_seat": np.quantile(
            sample.mean(axis=1), [0.025, 0.975]
        ).tolist(),
    }


def source_hashes():
    root = HERE.parents[3] / "src/colonist_rl/planner"
    return {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in (
            "human_opponent.py",
            "human_opening.py",
            "human_opening_v1.json",
            "human_spending.py",
            "human_spending.json",
            "policy.py",
        )
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    sources = source_hashes()
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(pair, range(N_BOARDS)))
    assert sources == source_hashes(), "policy sources changed during the paired comparison"
    summary = summarize(rows)
    (HERE / "match-strength.json").write_text(
        json.dumps(
            {
                "protocol": "One paired comparison on each of 32 fresh boards, eight in each focal seat. "
                "The focal seat is either the unchanged V8 or the complete human-trained policy. "
                "All other seats use unchanged V8. The board, initial deck, turn-indexed dice and "
                "steal streams are matched. Each seat can propose once per rolled turn, and the "
                "Practice winning-trade guard is active. These are simulated opponents.",
                "source_sha256": sources,
                "summary": summary,
                "games": rows,
            },
            indent=2,
        )
        + "\n"
    )
    print(json.dumps(summary, indent=2))
