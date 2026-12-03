"""Replay the first gain and loss with an accepted first divergence for each isolated rule."""

import json
from functools import partial
from unittest.mock import patch

from analyze import HERE, describe, published_rows
from study import IsolatedFocal, configure, legacy

from colonist_rl.contracts import RESOURCES


def resources(bundle):
    return {k: n for k, n in zip(RESOURCES, bundle) if n}


def replay(row, arm, turn, policy_type=IsolatedFocal):
    seat = row["seat"]
    steps = []
    advance = legacy.ChanceTape.step

    def record(tape, driver, view, action):
        result = advance(tape, driver, view, action)
        if view.context.turn_number == turn and view.context.has_rolled:
            step = {"version": view.context.version, "actor": view.player_id, "action": action.kind}
            step["focal_public_vp_before"] = next(
                p.victory_points for p in view.players if p.player_id == seat
            )
            step["focal_public_vp_after"] = next(
                p.victory_points for p in result.observation.players if p.player_id == seat
            )
            for key in ("target", "partner", "resource", "second_resource"):
                if getattr(action, key) is not None:
                    step[key] = getattr(action, key)
            if view.player_id == seat:
                step["focal_hand_before_action"] = resources(view.hand)
                step["legal_point_builds"] = [
                    [a.kind, a.target]
                    for a in view.legal_actions
                    if a.kind in ("BUILD_SETTLEMENT", "BUILD_CITY")
                ]
            if action.kind == "MARITIME_TRADE":
                step["give"] = resources(action.give)
                step["receive"] = resources(action.receive)
            if offer := view.context.offer:
                step["proposal"] = {
                    "from": offer.proposer,
                    "to": offer.recipient,
                    "give": resources(offer.give),
                    "receive": resources(offer.receive),
                }
            steps.append(step)
        return result

    with patch.object(legacy.ChanceTape, "step", record):
        if arm == "base":
            game = legacy.play(row["board"], seat, row["field"], "base")
        else:
            with patch.object(legacy, "Focal", partial(policy_type, mode=arm)):
                game = legacy.play(row["board"], seat, row["field"], "second")
    held_game = row["arms"][arm]
    if policy_type is IsolatedFocal:
        assert legacy.encode(game) == legacy.encode(held_game)
    else:
        assert game["deck"] == held_game["deck"]
        assert all(tuple(a) == tuple(b) for a, b in zip(game["rolls"], held_game["rolls"]))
    result = {
        "turn": steps,
        "winner": game["winner"],
        "scores": game["scores"],
        "complete_game_sha256": game["trace"],
    }
    if policy_type is not IsolatedFocal:
        later = [o for o in game["offers"] if o["turn"] > turn and o["occasion"] != "first"]
        result["later_second_offers"] = len(later)
        result["later_accepted_second_offers"] = sum(o["accepted"] for o in later)
    return result


def main():
    configure()
    rows, _ = published_rows()
    boards = {r["board"]: r for r in rows}
    output = []
    for arm in ("after_abstention", "after_refusal"):
        cases = describe(rows, arm)["first_accepted_second_examples"]
        if arm == "after_abstention":
            seen = 0
            for row in rows:
                for offer in row["arms"][arm]["offers"]:
                    if offer["occasion"] == "first" or not offer["accepted"]:
                        continue
                    if any(
                        kind in ("BUILD_CITY", "BUILD_SETTLEMENT")
                        for kind, _ in offer["focal_purchases"]
                    ):
                        continue
                    seen += 1
                    cases[f"accepted_without_point_build_{seen}"] = {
                        "board": row["board"],
                        "turn": offer["turn"],
                    }
                    if seen == 2:
                        break
                if seen == 2:
                    break
        for outcome, case in cases.items():
            row = boards[case["board"]]
            turn = case["turn"]
            output.append(
                {
                    "arm": arm,
                    "outcome": outcome,
                    "board": row["board"],
                    "focal_seat": row["seat"],
                    "field": row["field"],
                    "turn": turn,
                    "base": replay(row, "base", turn),
                    "alternative": replay(row, arm, turn),
                }
            )
    (HERE / "case-traces.json").write_text(json.dumps(output, indent=2) + "\n")


if __name__ == "__main__":
    main()
