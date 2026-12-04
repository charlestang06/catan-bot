"""Generate matched terminal labels from verified, locally generated development snapshots."""

import argparse
import base64
import gzip
import hashlib
import json
import os
import pickle
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from multiprocessing import get_context
from pathlib import Path

from colonist_rl.contracts import Action
from colonist_rl.race_action_effects import _key
from colonist_rl.v9_research import check_block, digest, read

FIELDS = ("human-proxy", "all-v9")


def finish(state, root, choice, tape):
    driver, focal = pickle.loads(state)
    env = driver.env
    assert env is driver.market.game
    view = driver.view
    who, turn = root["actor"], root["turn"]
    assert (view.player_id, view.context.turn_number, env.version) == (who, turn, root["version"])
    act = Action(**choice["action"])
    assert act in view.legal_actions
    if tape:
        driver.chance_seed = _key(driver.chance_seed, 971, turn, env.version)
    seed = driver.chance_seed
    follow = choice["follow"]
    paid = follow is None
    result = driver.step(act)
    while not (result.terminated or result.truncated):
        driver.maybe_offer(focal_policy=focal)
        if env.version >= env.max_steps:
            break
        view = driver.view
        move = focal.act(view) if view.player_id == driver.learner else driver.opponent_action()
        if follow is not None and view.player_id == who and view.context.kind == "PLAY_TURN":
            if view.context.turn_number == turn:
                settle = Action("BUILD_SETTLEMENT", target=follow)
                if settle in view.legal_actions:
                    move = settle
                    paid = True
            follow = None
        result = driver.step(move)
    return {
        "winner": result.winner if result.terminated and not result.truncated else None,
        "steps": env.version,
        "follow_completed": paid,
        "chance_seed": seed,
    }


def play(task):
    import torch

    torch.set_num_threads(1)
    root, field, winner, expected_steps, output = task
    path = Path(output)
    state = gzip.decompress(base64.b85decode(root["state"]))
    key = hashlib.sha256(state).hexdigest()
    if path.is_file():
        saved = json.loads(path.read_text())
        if saved["state_sha256"] != key:
            raise ValueError("incompatible cached fork root")
        return
    data = {k: v for k, v in root.items() if k != "state"}
    data.update(field=field, state_sha256=key, source_winner=winner)
    proven = False
    for choice in data["choices"]:
        outcomes = [finish(state, root, choice, tape) for tape in range(2)]
        choice["outcomes"] = outcomes
        if choice["action"] == root["stock"] and choice["follow"] is None:
            actual = (outcomes[0]["winner"], outcomes[0]["steps"])
            if actual != (winner, expected_steps):
                raise ValueError(
                    f"original tape does not replay {path.name}: {actual} vs {(winner, expected_steps)}"
                )
            proven = True
    assert proven
    for tape in range(2):
        assert len({c["outcomes"][tape]["chance_seed"] for c in data["choices"]}) == 1
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    os.replace(tmp, path)


def drive(panels, cache, output, workers):
    output.mkdir(parents=True, exist_ok=True)
    todo = {}
    for field in FIELDS:
        meta = read(panels / f"development-{field}" / "manifest.json")
        for board in meta["spec"]["boards"]:
            binding = dict(
                identity=meta["identity"],
                board=board,
                policy="v9-contest-fork-source",
                opponents=meta["spec"]["opponent_lineup"],
                max_game_steps=meta["spec"]["max_game_steps"],
            )
            todo[(field, board)] = (cache / f"{digest(binding)}.json", binding)
    futures, roots = set(), 0
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        while todo or futures:
            for (field, board), (path, binding) in list(todo.items()):
                if not path.exists():
                    continue
                data = read(path)
                check_block(data, binding)
                for game in data["rows"]:
                    if not game["terminated"] or game["truncated"] or game["winner"] is None:
                        raise ValueError(f"unfinished development source on {board}")
                    for root in game["fork_roots"]:
                        name = f"{board}-{root['focal']}-{root['version']}.json"
                        args = (root, field, game["winner"], game["steps"], str(output / name))
                        futures.add(pool.submit(play, args))
                        roots += 1
                del todo[field, board]
            if futures:
                done, futures = wait(futures, timeout=10, return_when=FIRST_COMPLETED)
                for future in done:
                    future.result()
                if done:
                    print(
                        f"{roots - len(futures)} completed / {roots} available roots; {len(todo)} source blocks pending",
                        flush=True,
                    )
            elif todo:
                time.sleep(8)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("panels", "cache", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    drive(args.panels, args.cache, args.output, args.workers)
