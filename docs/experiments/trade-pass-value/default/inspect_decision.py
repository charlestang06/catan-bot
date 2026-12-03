"""Replay the first v6 confirmation disagreement and inspect both players' next purchases."""

import argparse
from contextlib import ExitStack
from dataclasses import asdict
import gzip
import json
import math
from unittest.mock import patch

import run
from freeze import HERE
from colonist_rl.contracts import TradeOffer
from colonist_rl.adapters.observation_io import observation_to_dict
from verify import explain


def choose(panel, comparison):
    with gzip.open(HERE / panel / "cases.jsonl.gz", "rt") as stream:
        for row in map(json.loads, stream):
            learned = row["arms"]["learned"]
            reference = row["arms"][comparison]
            for candidate, base in zip(learned["windows"], reference["windows"]):
                assert candidate["prefix"] == base["prefix"] and candidate["turn"] == base["turn"]
                if candidate["sent"] == base["sent"]:
                    continue
                assert candidate["sent"] == candidate["fallback"] and base["sent"] is None
                if comparison == "pass":
                    assert base["fallback"] == candidate["sent"]
                    return row, candidate
                if candidate["accepted"]:
                    return row, candidate
                break
    return None, None


def inspect(panel, comparison):
    row, first = choose(panel, comparison)
    if row is None:
        return dict(panel=panel, differences=0)
    seat, turn = row["seat"], first["turn"]
    recipient = first["fallback"][0]
    recipient_turn = turn + (recipient - seat) % 4
    slot = next(s for s in run.BOARDS[str(row["board"])]["slots"] if s["seat"] == seat)
    result = dict(
        panel=panel,
        board=row["board"],
        seat=seat,
        turn=turn,
        history=first["prefix"],
        reference=comparison,
        offer=first["fallback"],
        recipient=recipient,
        recipient_next_turn=recipient_turn,
        arms={},
    )
    views = []
    for name in ("learned", comparison):
        inspected = []
        after_trade = {}
        original_step, original_check = run.Chance.step, run.check_choice

        def record_step(tape, env, view, action):
            t, actor = view.context.turn_number, view.player_id
            if (t, actor) in ((turn, seat), (recipient_turn, recipient)):
                inspected.append(
                    dict(
                        turn=t,
                        actor=actor,
                        action=asdict(action),
                        free_road=bool(view.context.free_roads),
                    )
                )
            stepped = original_step(tape, env, view, action)
            if (
                t == turn
                and actor == recipient
                and action.kind == "ACCEPT_TRADE"
                and view.context.offer.proposer == seat
            ):
                after = stepped.observation
                assert after.player_id == seat
                after_trade.update(
                    hand=list(after.hand),
                    legal_paid=sorted({a.kind for a in after.legal_actions} & run.PAID),
                )
            return stepped

        def capture(view, choice):
            if (
                isinstance(choice, TradeOffer)
                and view.player_id == seat
                and view.context.turn_number == turn
            ):
                if run.terms(choice) == first["fallback"]:
                    views.append((observation_to_dict(view), explain(view, choice)))
            return original_check(view, choice)

        with ExitStack() as stack:
            stack.enter_context(patch.object(run.Chance, "step", new=record_step))
            stack.enter_context(patch.object(run, "check_choice", new=capture))
            replay = run.simulate(row["board"], slot, name)
        stored = row["arms"][name]
        assert replay["trace"] == stored["trace"] and replay["winner"] == stored["winner"]
        w = next(w for w in replay["windows"] if w["turn"] == turn)
        result["arms"][name] = dict(
            trace=replay["trace"],
            winner=replay["winner"],
            sent=w["sent"],
            accepted=w.get("accepted"),
            actions=inspected,
            after_acceptance=after_trade or None,
        )
    assert views and all(v == views[0] for v in views)
    view, explanation = views[0]
    result.update(observation=view, model=explanation)
    weights = json.loads((HERE.parent / "model/coefficients.json").read_bytes())
    standardized = [
        (explanation["features"][f] - mu) / sd
        for f, mu, sd in zip(weights["features"], weights["center"], weights["scale"], strict=True)
    ]
    scores = [
        intercept
        + math.fsum(x * slope[i] for x, slope in zip(standardized, weights["slopes"], strict=True))
        for i, intercept in enumerate(weights["intercepts"])
    ]
    for target, score in zip(
        ("focal_send_minus_pass", "recipient_send_minus_pass"), scores, strict=True
    ):
        assert math.isclose(score, explanation[target], abs_tol=1e-12)
    result["independent_weighted_sum"] = scores
    assert (scores[0] < 0 and scores[1] > 0) == explanation["pass"]
    if comparison == "pass":
        assert explanation["pass"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "panel", choices=["pilot", "confirmation", "replication"], default="confirmation", nargs="?"
    )
    parser.add_argument("--comparison", choices=["pass", "default"], default="pass")
    args = parser.parse_args()
    panel = args.panel
    result = inspect(panel, args.comparison)
    output = "first-decision.json" if args.comparison == "pass" else "first-accepted-learned.json"
    (HERE / panel / output).write_text(json.dumps(result, indent=2) + "\n")
    print(panel, result.get("board"), result.get("turn"), "inspection saved")
