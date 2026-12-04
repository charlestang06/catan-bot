"""Learn to forecast public economic development from the second setup settlement."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from capture import ARENA, FIRST, HERE, PILOT

from colonist_rl.planner.opening_position_value import FEATURE_NAMES, opening_slate, setup_stage
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match


def setup(slot):
    board, seat, chance = (slot[k] for k in ("board", "seat", "chance"))
    driver = new_match(board, seat, "heuristics")
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    peers = set()
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        rival = (seat + offset) % 4
        if role == "v8":
            peers.add(rival)
        driver.policies[rival] = (
            ARENA["PlannerPolicy"]() if role == "v8" else ARENA["Specialist"](role, chance)
        )
    focal = ARENA["PlannerPolicy"]()
    tape = ChanceTape(chance, driver, reuse_observations=True)
    records = {}
    for _ in range(16):
        driver.maybe_offer(focal_policy=focal)
        view = driver.view
        move = focal.act(view) if view.player_id == seat else driver.opponent_action()
        if view.player_id in peers and setup_stage(view) == 2:
            records[(view.player_id - seat) % 4] = opening_slate(view, move)[0].features
        tape.step(driver, view, move)
    assert len(records) == len(peers)
    return {"board": board, "opening": records}


def schedule():
    archive = map(
        json.loads, gzip.decompress((PILOT / "end-turns.jsonl.gz").read_bytes()).splitlines()
    )
    for r in archive:
        if r["board"] < 999342256:
            yield {k: r[k] for k in ("board", "seat", "chance", "field")}
    for i in range(1664):
        board, seat = FIRST + i, i // 2 % 4
        yield {
            "board": board,
            "seat": seat,
            "field": ARENA["FIELDS"][i % 2],
            "chance": ARENA["_key"](board, 1013000, seat),
        }


def fit(setups, games):
    xs, ys, weights = [], [], []
    count = 0
    for game in games:
        count += 1
        sites = setups[game["board"]]
        ends = game["ends"]
        for seat, site in sites.items():
            # Three turns capture the ramp from initial resources to repeat production.
            visible = np.array(
                [ends[min(t - 1, len(ends) - 1)]["x"][int(seat) - 1] for t in (6, 10, 14)]
            )
            # Reward both visible scoring and productive assets before games usually end.
            target = visible[:, 0] + 0.65 * visible[:, 4] + 0.20 * visible[:, 1]
            xs.append(site)
            ys.append(target.mean())
            weights.append(1 / len(sites))
    x, y, w = np.asarray(xs), np.asarray(ys), np.asarray(weights)
    w /= w.sum()
    mean = w @ x
    scale = np.sqrt(w @ (x - mean) ** 2).clip(0.1)
    z = (x - mean) / scale
    ridge = 0.12
    coef = np.linalg.solve(
        (z * w[:, None]).T @ z + ridge * np.eye(z.shape[1]), (z * w[:, None]).T @ (y - w @ y)
    )
    return {
        "inputs": FEATURE_NAMES,
        "games": count,
        "examples": len(x),
        "ridge": ridge,
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "coef": coef.tolist(),
        "intercept": float(w @ y),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("capture", "fit"))
    p.add_argument("path", type=Path, help="training-only setup archive")
    p.add_argument("--games", type=Path, default=HERE / "games.jsonl.gz")
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    if args.action == "capture":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            records = list(pool.map(setup, schedule(), chunksize=8))
        assert len(records) == len({r["board"] for r in records}) == 1920
        args.path.write_bytes(
            gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in records), mtime=0)
        )
    else:
        sites = {
            r["board"]: r["opening"]
            for r in map(json.loads, gzip.decompress(args.path.read_bytes()).splitlines())
        }
        assert len(sites) == 1920
        with gzip.open(args.games) as corpus:
            games = (r for r in map(json.loads, corpus) if r["board"] in sites)
            model = fit(sites, games)
        assert model["games"] == len(sites)
        (HERE / "opening.json").write_text(json.dumps(model, indent=2) + "\n")


if __name__ == "__main__":
    main()
