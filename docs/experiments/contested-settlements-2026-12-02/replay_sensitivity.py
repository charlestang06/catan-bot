"""Reconstruct archived disagreements and replay eight additional paired futures per root."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from tools.settlement_study import TABLE, geometry, replay, shared_action

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker
from tools.joint_strategy_match import ChanceTape, _opponent, new_match, play_setup

FUTURES = 8
FUTURE_DOMAIN = 221603


def audit(packet):
    if not packet["splits"]:
        return
    driver = new_match(packet["board"], packet["seat"], TABLE)
    play_setup(driver)
    tape = ChanceTape(packet["seed"], driver, reuse_observations=True)
    parent = PublicTurnPlannerPolicy()
    by_version = {
        entry["observation"]["observation"]["context"]["version"]: entry for entry in packet["splits"]
    }
    view = driver.view
    while by_version:
        split = by_version.pop(view.context.version, None)
        if split is not None:
            view_document = json.loads(json.dumps(observation_to_dict(view)))
            assert view_document == split["observation"]
            archived = view_from_dict(split["observation"])
            _, adjacent, _, _ = geometry(archived)
            sites = [point["site"] for point in split["probabilities"]]
            incumbent, ties, winning = shared_action(view, parent)
            assert not winning
            outcomes = []
            for index in range(FUTURES + 1):
                if index == 0:
                    seed = tape.seed
                else:
                    seed = _key(tape.seed, FUTURE_DOMAIN, view.context.version, index)
                stream = deepcopy(tape)
                stream.seed = seed
                arms = {}
                for name, stored in split["arms"].items():
                    action = Action(**stored["action"])
                    assert action in view.legal_actions and ties[action] == split["points"]
                    outcome = replay(driver, stream, view, action, sites, adjacent)
                    if index == 0:
                        assert json.loads(json.dumps(outcome)) == {
                            k: v for k, v in stored.items() if k != "action"
                        }
                    arms[name] = outcome
                c, f = (arms[name]["rolls"] for name in ("control", "forecast"))
                assert c[:len(f)] == f[:len(c)]
                outcomes.append({"seed": seed, "arms": arms})
            yield {"board": packet["board"], "seat": packet["seat"],
                   "turn": view.context.turn_number, "version": view.context.version,
                   "futures": outcomes}
        else:
            incumbent = None
        if not by_version:
            break
        if view.player_id != driver.learner:
            action = _opponent(driver, view)
        else:
            action = incumbent if incumbent is not None else shared_action(view, parent)[0]
        result = tape.step(driver, view, action)
        assert not result.terminated and not result.truncated
        view = result.observation


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screen", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    _configure_worker()
    replays = []
    for path in sorted(args.screen.glob("20*-?.json")):
        replays.extend(audit(json.loads(path.read_text())))
    args.output.write_text(json.dumps(replays, indent=2) + "\n")
