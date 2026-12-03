"""Experimental v7 player with one calibrated road reconsideration per game."""

import json

import collect
import forecast
from counsel import alternative

from colonist_rl.planner.policy import PlannerPolicy


class RoadReconsiderationPolicy(PlannerPolicy):
    """Create one instance for each playing seat and game."""

    def __init__(self):
        super().__init__()
        self.identity += "+road-reconsideration"
        self.model = json.loads((forecast.HERE / "model.json").read_text())
        self.seen_sites = set()
        self.first_change = None

    def act(self, view):
        road = super().act(view)
        if self.first_change is not None:
            return road
        site, route = self.destination_plan.target, self.destination_plan.route
        if not collect.nominated(view, road, site, route, self.seen_sites):
            return road
        self.seen_sites.add(site)
        other = alternative(view, self, road)
        if other is None:
            return road
        features, _ = collect.public_features(view, site, route)
        chance = forecast.estimate(features, self.model)
        if chance > 0.65:
            return road
        self.first_change = {
            "turn": view.context.turn_number,
            "version": view.context.version,
            "site": site,
            "route": list(route),
            "forecast": chance,
            "road": collect.run.compact(road),
            "alternative": collect.run.compact(other),
            "observation": collect.run.digest(collect.observation_to_dict(view)),
        }
        return other


def play_on_board(board):
    """Run the challenger through its ordinary public act and proposal methods."""
    driver, _, tape, seat, _ = collect.fresh(board)
    actor = RoadReconsiderationPolicy()
    for _ in range(5000):
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        action = actor.act(view) if view.player_id == seat else driver.opponent_action()
        result = tape.step(driver, view, collect._action(view, action))
        if result.terminated or result.truncated:
            break
    else:
        raise RuntimeError(f"Game {board} exceeded 5000 steps")
    scores = list(driver.env._actual_vp())
    assert result.terminated and not result.truncated and scores[result.winner] >= 10
    return {
        "board": board,
        "seat": seat,
        "winner": result.winner,
        "scores": scores,
        "intervention": actor.first_change,
    }
