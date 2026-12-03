"""Compare normal two-method policy entry points to the published smoke trajectories."""

import gzip
import json
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "gameplay"))
import reference
from trial import Table, PlannerPolicy, check_choice, offer_window, propose_goal_trade
from live_policy import TournamentBuildValuePolicy


def replay(board, slot):
    table = Table(board, slot, ["full"])
    policy = TournamentBuildValuePolicy()
    table.ordinary[slot["seat"]] = policy
    while True:
        view = table.env.observe()
        actor, turn = view.player_id, view.context.turn_number
        if offer_window(view) and (turn, actor) not in table.seen:
            table.seen.add((turn, actor))
            if actor in table.specialists:
                offer = propose_goal_trade(view)
            else:
                offer = table.ordinary[actor].propose(view)
            if offer:
                check_choice(view, offer)
                if actor == table.seat:
                    protected = PlannerPolicy.propose(policy, view)
                    # Read the tracker only to annotate the audit record.
                    table.dispatch(view, offer, protected, policy.forecast_tracker.prefix(view))
                else:
                    table.dispatch(view, offer)
                continue
        result = table.play_action(view)
        if result.truncated or result.terminated:
            assert result.terminated and result.winner is not None
            return dict(winner=result.winner, turns=turn, trace=table.history.hexdigest(), offers=table.offers)


if __name__ == "__main__":
    with gzip.open(HERE / "gameplay/smoke/cases.jsonl.gz", "rt") as stream:
        expected = {(r["board"],r["seat"]):r["arms"]["full"] for r in map(json.loads, stream)}
    for board, slot in reference.jobs("smoke"):
        saved = expected[board, slot["seat"]]
        result = json.loads(json.dumps(replay(board, slot)))
        assert all(result[k] == saved[k] for k in result)
    print(f"Verified standard act/propose entry points in {len(expected)} full smoke games")
