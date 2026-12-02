"""Share only identical actions and fork at exact simulator disagreements."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from copy import deepcopy
from dataclasses import asdict

from tools.joint_strategy_match import _action, _opponent


class _Trace:
    def __init__(self):
        self.digest = hashlib.sha256()
        self.actions = Counter()
        self.first_city = None
        self.first_settlement = None

    def copy(self):
        fork = _Trace()
        fork.digest = self.digest.copy()
        fork.actions = self.actions.copy()
        fork.first_city = self.first_city
        fork.first_settlement = self.first_settlement
        return fork

    def step(self, driver, tape, view, action):
        self.digest.update(json.dumps((view.player_id, asdict(action)), sort_keys=True).encode())
        if view.player_id == driver.learner:
            self.actions[action.kind] += 1
            if self.first_city is None and action.kind == "BUILD_CITY":
                self.first_city = view.context.turn_number
            if self.first_settlement is None and action.kind == "BUILD_SETTLEMENT":
                self.first_settlement = view.context.turn_number
        return tape.step(driver, view, action)

    def complete(self, driver, tape, result):
        if not result.terminated or result.truncated or result.winner is None or driver.offers:
            raise ValueError("need a resolved game with no domestic offers")
        final = driver.env.observe(driver.learner)
        own = next(p for p in final.players if p.player_id == driver.learner)
        return {
            "winner": result.winner,
            "won": result.winner == driver.learner,
            "focal_vp": final.own_victory_points,
            "steps": driver.env.version,
            "rolls": tuple(tape.rolls),
            "trace_sha256": self.digest.hexdigest(),
            "focal_actions": dict(self.actions),
            "first_city_turn": self.first_city,
            "first_settlement_turn": self.first_settlement,
            "final_longest_road": own.has_longest_road,
            "final_largest_army": own.has_largest_army,
        }


def finish_matched(driver, tape, actors, *, on_split=None):
    """Return matched outcomes and work, optionally journaling exact public splits."""
    if not actors:
        raise ValueError("need at least one focal policy")
    pending = [(driver, tape, tuple(actors), _Trace(), None)]
    outcomes = {}
    executed = 0
    while pending:
        current, stream, names, trace, result = pending.pop()
        while result is None or not (result.terminated or result.truncated):
            view = (
                result.observation
                if result is not None and stream.reuse_observations
                else current.view
            )
            choices = {}
            if view.player_id == current.learner:
                for name in names:
                    action = _action(view, actors[name].act(view))
                    choices.setdefault(action, []).append(name)
            else:
                choices[_opponent(current, view)] = names
            if len(choices) > 1 and on_split is not None:
                on_split(view, choices)
            for action, subset in tuple(choices.items())[:-1]:
                fork, branch_stream, branch_trace = (
                    deepcopy(current),
                    deepcopy(stream),
                    trace.copy(),
                )
                branch_result = branch_trace.step(fork, branch_stream, view, action)
                pending.append((fork, branch_stream, tuple(subset), branch_trace, branch_result))
                executed += 1
            action, names = next(reversed(choices.items()))
            result = trace.step(current, stream, view, action)
            executed += 1
        result_row = trace.complete(current, stream, result)
        outcomes.update((name, result_row) for name in names)
    return outcomes, executed
