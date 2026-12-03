"""Give all four planners access to the same priced proposal mechanism."""

import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.training import _MatchDriver
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match
from tools.turn_win_study import _action

HERE = Path(__file__).resolve().parent
DOMAIN = 974623
BOARDS = range(974623000, 974623048)
ARMS = ("single", "after-abstention", "second-window")


def play(board, seat, timing):
    env = new_match(board, seat, "heuristics").env
    actors = [PlannerPolicy() for _ in range(4)]
    # Each player owns a normal focal dispatcher for its outgoing proposals.
    # Route a reply through the proposing owner's dispatcher to record the result.
    dispatchers = [
        _MatchDriver(env, i, board, planner_trade_timing=timing if i == seat else "second-window")
        for i in range(4)
    ]
    tape = ChanceTape(_key(board, DOMAIN, seat), dispatchers[seat], reuse_observations=True)
    deck = hashlib.sha256(json.dumps(env.game.state.development_listdeck).encode()).hexdigest()
    for _ in range(5000):
        turn = env.observe().context.turn_owner
        driver = dispatchers[turn]
        driver.maybe_offer(focal_policy=actors[turn])
        view = env.observe()
        action = _action(view, actors[view.player_id].act(view))
        result = tape.step(driver, view, action)
        for i in range(4):
            env.observe(i)
        if result.terminated or result.truncated:
            scores = list(env._actual_vp())
            assert result.terminated and not result.truncated and scores[result.winner] >= 10
            return {
                "winner": result.winner,
                "scores": scores,
                "rolls": tape.rolls,
                "deck": deck,
                "sent": [d.focal_offers for d in dispatchers],
                "accepted": [d.focal_offers_accepted for d in dispatchers],
            }
    raise RuntimeError(f"Unresolved board {board}")


def run(board):
    seat = (board - BOARDS.start) % 4
    games = {m: play(board, seat, m) for m in ARMS}
    for game in games.values():
        assert game["deck"] == games["single"]["deck"]
        assert all(a == b for a, b in zip(game["rolls"], games["single"]["rolls"]))
    return {"board": board, "seat": seat, "games": games}


if __name__ == "__main__":
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(run, BOARDS, chunksize=1))
    raw = b"".join(json.dumps(r, sort_keys=True).encode() + b"\n" for r in rows)
    (HERE / "open-table-games.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    results = {}
    for arm in ARMS:
        wins = np.array([r["games"][arm]["winner"] == r["seat"] for r in rows], dtype=int)
        control = np.array([r["games"]["single"]["winner"] == r["seat"] for r in rows], dtype=int)
        diff = wins - control
        rng = np.random.default_rng(DOMAIN)
        boot = rng.choice(diff, (20000, len(diff))).mean(axis=1)
        results[arm] = {
            "wins": int(wins.sum()),
            "gained": int((diff > 0).sum()),
            "lost": int((diff < 0).sum()),
            "delta_pp": 100 * diff.mean(),
            "ci95_pp": (100 * np.quantile(boot, [0.025, 0.975])).tolist(),
        }
    (HERE / "open-table.json").write_text(json.dumps(results, indent=2) + "\n")
    print(results)
