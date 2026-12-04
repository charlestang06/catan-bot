"""Play the observed league decision forward in eight common public-compatible worlds."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent / "claim"))
from claim import ClaimPlanner, find_claim

from tools import public_fact_replay

sys.path.insert(0, str(HERE.parents[1] / "second-tournament-replay"))
from native_replay import implant

BUILDER = HERE.parents[1] / "army-purchase-continuations/candidate.py"
spec = importlib.util.spec_from_file_location("world_sampler_for_league_claim", BUILDER)
world = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = world
spec.loader.exec_module(world)
HUMAN = (4, 5, 0, 10)
ARMS = ("stock", "claim", "human_roads", "searched_roads")


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def observation():
    file = ROOT / "datasets/stac-decisions-v1/holdout/decisions.jsonl.gz"
    with gzip.open(file, "rt") as stream:
        row = next(r for r in map(json.loads, stream) if r["id"] == "s2-league1-game1:ordinary:249")
    view = view_from_dict(row["observation"])
    assert view.player_id == 1 and view.context.turn_number == 71 and view.own_victory_points == 7
    assert tuple(view.hand) == (4, 5, 4, 2, 0)
    return view


def play(snapshot, arm, searched):
    driver, _, chance = deepcopy(snapshot)
    seat = driver.learner
    turn = driver.view.context.turn_number
    actor = ClaimPlanner() if arm == "claim" else PlannerPolicy()
    path = {"human_roads": HUMAN, "searched_roads": searched}.get(arm, ())
    initial_deck = digest(driver.env.game.state.development_listdeck)
    moves = []
    events = []
    end_turn = None
    index = 0
    for step in range(5000):
        if step:
            driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if view.player_id == seat:
            move = (
                PlannerPolicy.act(actor, view)
                if arm == "claim" and view.context.turn_number != turn
                else actor.act(view)
            )
            if index < len(path):
                assert view.context.turn_number == turn
                move = next(
                    a
                    for a in view.legal_actions
                    if a.kind == "BUILD_ROAD" and a.target == path[index]
                )
                index += 1
        else:
            move = driver.opponent_action()
        assert any(move is a for a in view.legal_actions)
        events.append([view.context.version, view.player_id, asdict(move)])
        result = chance.step(driver, view, move)
        after = result.observation
        if view.context.turn_number == turn:
            if view.player_id == seat:
                moves.append(
                    {
                        "kind": move.kind,
                        "target": move.target,
                        "partner": move.partner,
                        "give": list(move.give),
                        "receive": list(move.receive),
                        "points": driver.env._actual_vp()[seat],
                        "holds": after.players[seat].has_longest_road,
                    }
                )
            if after.context.turn_number != turn or result.terminated:
                end_turn = {
                    "points": driver.env._actual_vp()[seat],
                    "held_award": after.players[seat].has_longest_road,
                    "trail": after.players[seat].longest_road,
                }
        assert not result.truncated
        if result.terminated:
            assert end_turn and index == len(path)
            points = list(driver.env._actual_vp())
            assert points[result.winner] >= 10
            if path:
                assert (
                    moves[3]["points"] == 9
                    and moves[3]["holds"]
                    and [r["target"] for r in moves[:4]] == list(path)
                )
            return (
                {
                    "root_moves": moves,
                    "end_of_turn": end_turn,
                    "winner": result.winner,
                    "scores": points,
                    "end_turn": view.context.turn_number,
                    "trace": digest(events),
                    "claim_intervened": bool(getattr(actor, "decisions", [])),
                },
                chance.rolls,
                initial_deck,
            )
    raise ValueError("Unfinished world")


def sampled_world(view, seed):
    # The league uses a different public shoreline from the default Catanatron map.
    class LeagueGame(public_fact_replay.FourPlayerGame):
        def reset(self, *args, **kwargs):
            super().reset(*args, **kwargs)
            implant(self, view.board)
            assert self.board == view.board
            return self.observe()

    with patch.object(public_fact_replay, "FourPlayerGame", LeagueGame):
        return world.public_world(view, seed)


def one(i):
    v = observation()
    seed = world._seed(811360, 249, i)
    status, route, _ = find_claim(v)
    assert status == "proved" and len(route) == 4
    try:
        snapshot = sampled_world(v, seed)
    except ValueError as error:
        return {"index": i, "seed": seed, "unavailable": str(error)}
    runs = {a: play(snapshot, a, route) for a in ARMS}
    ref = runs["stock"]
    for _, dice, deck in runs.values():
        assert deck == ref[2] and all(x == y for x, y in zip(ref[1], dice))
    assert ref[0]["root_moves"][0]["kind"] == "PLAY_KNIGHT_CARD"
    return {
        "index": i,
        "seed": seed,
        "deck": ref[2],
        "search": list(route),
        "branches": {a: v[0] for a, v in runs.items()},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    file = HERE / "results.json"
    info = {
        "sampler_commit": "8e53e2ef",
        "sampler_sha256": hashlib.sha256(BUILDER.read_bytes()).hexdigest(),
        "public_view_sha256": digest(asdict(observation())),
        "protocol_sha256": hashlib.sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(one, range(8)))
    else:
        rows = json.loads(file.read_bytes())["worlds"]
    assert [r["index"] for r in rows] == list(range(8)) and all(
        r["seed"] == world._seed(811360, 249, r["index"]) for r in rows
    )
    valid = [r for r in rows if "branches" in r]
    summary = {
        a: {
            "held_end_turn": sum(r["branches"][a]["end_of_turn"]["held_award"] for r in valid),
            "focal_wins": sum(r["branches"][a]["winner"] == 1 for r in valid),
            "root_points": dict(
                sorted(
                    Counter(str(r["branches"][a]["end_of_turn"]["points"]) for r in valid).items()
                )
            ),
        }
        for a in ARMS
    }
    result = {**info, "worlds": rows, "available": len(valid), "summary": summary}
    if args.mode == "run":
        file.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(file.read_bytes())
    if args.mode == "replay":
        assert one(0) == rows[0]
    print(len(valid), summary, flush=True)


if __name__ == "__main__":
    main()
