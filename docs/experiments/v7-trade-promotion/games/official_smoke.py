"""Reproduce excluded smoke games through the repository's ordinary match dispatcher."""

from collections import Counter
from dataclasses import asdict
import gzip
import hashlib
import json
import random

from freeze import HERE
from continuations import encode, seed, write_file
from run import ARMS, native, terms
from colonist_rl.planner import PlannerPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.training import _MatchDriver


def ordinary_dispatch(row, arm, *, rivals=PlannerPolicy):
    board, seat, chance = row["board"], row["seat"], row["chance"]
    env = corrected_game(cache_observations=True)
    env.reset(board)
    driver = _MatchDriver(env, seat, board, (), opponent_lineup=("heuristic",)*3)
    if "clockwise" in row:
        assert row["clockwise"] == ["v7"] * 3
    driver.policies = {p:rivals() for p in range(4) if p != seat}
    focal = native(arm)
    deck = env.game.state.development_listdeck
    deck.sort()
    random.Random(seed(chance, "deck")).shuffle(deck)
    env._rng_state = random.Random(seed(chance, "residual")).getstate()
    steals = Counter()
    trace = hashlib.sha256()
    for _ in range(10000):
        view = driver.view
        turn, player = view.context.turn_number, view.player_id
        count = driver.offers
        driver.maybe_offer(focal_policy=focal)
        if driver.offers != count:
            submitted = driver.view.context.offer
            trace.update(encode([turn, player, "offer", terms(submitted)]))
            assert driver.offers == count + 1
        after = driver.view
        actor = after.player_id
        action = focal.act(after) if actor == seat else driver.opponent_action()
        assert any(action is legal for legal in after.legal_actions)
        trace.update(encode([turn, actor, "act", asdict(action)]))
        if action.kind == "ROLL":
            env._rng_state = random.Random(seed(chance, "dice", turn)).getstate()
        elif action.kind == "MOVE_ROBBER" and action.partner is not None:
            env._rng_state = random.Random(seed(chance, "steal", turn, steals[turn])).getstate()
            steals[turn] += 1
        result = driver.step(action)
        if result.terminated:
            env.assert_resource_conservation()
            return dict(board=board, seat=seat, arm=arm, trace=trace.hexdigest(), winner=result.winner,
                        sent=driver.focal_offers, accepted=driver.focal_offers_accepted)
        assert not result.truncated
    raise ValueError("incomplete replay")


def verify():
    with gzip.open(HERE / "smoke/cases.jsonl.gz", "rt") as stream:
        rows = list(map(json.loads, stream))
    replays = []
    for row in rows:
        for arm in ARMS:
            old = row["arms"][arm]
            current = ordinary_dispatch(row, arm)
            assert current["trace"] == old["trace"] and current["winner"] == old["winner"], current
            assert current["sent"] == sum(w["sent"] is not None for w in old["windows"])
            assert current["accepted"] == sum(w.get("accepted", False) for w in old["windows"])
            replays.append(current)
    write_file(HERE / "smoke/official-replays.json", (json.dumps(replays, indent=2) + "\n").encode())
    print(f"{len(replays)} native _MatchDriver trajectories reproduced", flush=True)


if __name__ == "__main__":
    verify()
