"""Replay the frozen expansion forks and repeated-use panel."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from projects import decide

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match
from tools.turn_win_study import _action

HERE = Path(__file__).resolve().parent
POLICY = Path(__import__("colonist_rl").__file__).resolve().parents[2]
DOMAIN = 918574
SEED = DOMAIN * 1000


def dump(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(dump(value)).hexdigest()


def compact(action):
    return {k: v for k, v in asdict(action).items() if v is not None and v != (0,) * 5}


def setup(board):
    i = (board - SEED) % 100
    seat, table = i // 2 % 4, ("hybrid", "peer")[i % 2]
    driver = new_match(board, seat, "heuristics" if table == "peer" else "hybrid")
    if table == "peer":
        driver.policies = {p: PlannerPolicy(funding=False) for p in driver.policies}
        assert {p.identity for p in driver.policies.values()} == {"public-planner-v5"}
    actor = PlannerPolicy()
    assert actor.identity == "public-planner-v7"
    return (
        driver,
        actor,
        ChanceTape(_key(board, DOMAIN, seat), driver, reuse_observations=True),
        seat,
        table,
    )


def play(board, mode, root=None, forced=None, future=None):
    driver, actor, tape, seat, table = setup(board)
    deck = digest(driver.env.game.state.development_listdeck)
    events, eligible, changes = hashlib.sha256(), [], []
    first = None
    comparison_root = None
    target_events = {}
    measurements = Counter()
    for _ in range(5000):
        before = driver.view.context.version
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if view.context.version != before:
            events.update(dump(["offer", asdict(view.context.offer)]))
        if view.player_id == seat:
            base = actor.act(view)
            action = base
            # Forced forks return to ordinary v7 immediately after the root.
            evaluate = mode in {"locate", "repeat", "control"} or (mode == "fork" and first is None)
            prediction = decide(view, actor, base) if evaluate else None
            if prediction:
                choices, pick, reasoning = prediction
                menu = {name: compact(a) for name, a in choices.items()}
                info = {
                    "turn": view.context.turn_number,
                    "version": view.context.version,
                    "base": compact(base),
                    "recommended": pick,
                    "choices": menu,
                    **reasoning,
                }
                eligible.append(info)
                if first is None:
                    first = info
                    comparison_root = {
                        **info,
                        "seat": seat,
                        "table": table,
                        "board": board,
                        "prefix": events.hexdigest(),
                        "observation": digest(observation_to_dict(view)),
                        "private_hands": digest(
                            {
                                k: v
                                for k, v in driver.env.game.state.player_state.items()
                                if k.endswith("_IN_HAND")
                            }
                        ),
                        "remaining_deck": digest(driver.env.game.state.development_listdeck),
                    }
                    if mode == "locate":
                        return comparison_root
                    if mode == "fork":
                        if comparison_root != root:
                            raise ValueError("Root reconstruction mismatch")
                        tape = ChanceTape(future, driver, reuse_observations=True)
                        deck = digest(driver.env.game.state.development_listdeck)
                        action = choices[forced]
                if mode == "repeat":
                    action = choices[pick]
                if action != base:
                    changes.append([view.context.turn_number, compact(base), compact(action)])
            if first is not None:
                since = view.context.turn_number - first["turn"]
                if action.kind == "BUILD_SETTLEMENT" and action.target == first["site"]:
                    target_events.setdefault("site_turns", since // 4)
                if action.kind == "BUILD_CITY":
                    target_events.setdefault("any_city_turns", since // 4)
                    if action.target == first["city_site"]:
                        target_events.setdefault("selected_city_turns", since // 4)
                if action.kind in {"BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}:
                    target_events.setdefault("next_purchase", [action.kind, since // 4])
            if action.kind in {
                "BUILD_SETTLEMENT",
                "BUILD_CITY",
                "BUILD_ROAD",
                "BUY_DEVELOPMENT_CARD",
            } and view.context.kind not in {"BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"}:
                measurements[action.kind] += 1
        else:
            action = driver.opponent_action()
        events.update(
            dump([view.context.version, view.context.turn_number, view.player_id, compact(action)])
        )
        result = tape.step(driver, view, _action(view, action))
        if result.terminated or result.truncated:
            break
    else:
        raise ValueError("Game exceeded 5000 steps")
    assert result.terminated and not result.truncated and result.winner == driver.env.winner
    if mode == "locate":
        return None
    scores = list(driver.env._actual_vp())
    assert scores[result.winner] >= 10 and scores == [
        driver.env.observe(p).own_victory_points for p in range(4)
    ]
    for turn, rolled in tape.rolls:
        rng = random.Random(_key(tape.seed, 0, turn))
        assert rng.randint(1, 6) + rng.randint(1, 6) == rolled
    if mode == "fork":
        assert first is not None
    return {
        "board": board,
        "seat": seat,
        "table": table,
        "winner": result.winner,
        "wins": result.winner == seat,
        "scores": scores,
        "deck": deck,
        "rolls": tape.rolls,
        "trace": events.hexdigest(),
        "eligible": len(eligible),
        "first": comparison_root,
        "changes": changes,
        "builds": dict(measurements),
        "observed": target_events,
    }


def verify_pair(a, b):
    assert a["first"] == b["first"] and a["deck"] == b["deck"]
    assert all(x == y for x, y in zip(a["rolls"], b["rolls"]))


def run_board(job):
    role, board = job
    if role == "validation":
        a, b = (play(board, mode) for mode in ("control", "repeat"))
        verify_pair(a, b)
        if not b["changes"]:
            assert a["trace"] == b["trace"]
        return {"board": board, "v7": a, "candidate": b}
    root = play(board, "locate")
    if root is None:
        return {"board": board, "root": None, "pairs": []}
    pairs = []
    for case in range(2):
        future = _key(board, DOMAIN, 100 + case)
        runs = {}
        seen = {}
        for label, action in root["choices"].items():
            key = digest(action)
            if key not in seen:
                seen[key] = play(board, "fork", root, label, future)
                if runs:
                    verify_pair(next(iter(runs.values())), seen[key])
            runs[label] = seen[key]
        pairs.append({"future": future, "arms": runs})
    return {"board": board, "root": root, "pairs": pairs}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    assert (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=POLICY, text=True).strip()
        == "e57c8ffc38b731d4685032e67fa937e648ddb8ba"
    )
    assert not subprocess.check_output(["git", "diff", "HEAD", "--", "src", "tools"], cwd=POLICY)
    files = ["PROTOCOL.md", "projects.py", "run.py"]
    receipt = {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in files}
    receipt.update(
        engine=verify_engine_installation(), source="e57c8ffc38b731d4685032e67fa937e648ddb8ba"
    )
    if args.smoke:
        row = run_board(("validation", SEED + 998))
        print("smoke complete", row["v7"]["eligible"], len(row["candidate"]["changes"]))
        return
    (HERE / "freeze.json").write_bytes(dump(receipt) + b"\n")
    tasks = [
        (role, SEED + off + i)
        for i in range(32)
        for role, off in (("discovery", 0), ("validation", 100))
    ]
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        for i, (job, row) in enumerate(zip(tasks, pool.map(run_board, tasks), strict=True)):
            path = HERE / (job[0] + ".jsonl.gz")
            with path.open("wb" if i < 2 else "ab") as stream:
                stream.write(gzip.compress(dump(row) + b"\n", mtime=0))
            print(f"{job[0]} {i // 2 + 1}/32", flush=True)
    assert all(
        hashlib.sha256((HERE / name).read_bytes()).hexdigest() == receipt[name] for name in files
    )


if __name__ == "__main__":
    main()
