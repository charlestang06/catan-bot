"""Replay the Knight-enabled panels through the shipped PlannerPolicy offer and action API."""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.planner import PlannerPolicy
from tools.joint_strategy_match import ChanceTape, new_match
from tools.protected_price_study import TRADE_PROMPTS, response

HERE = Path(__file__).resolve().parent


def replay(row):
    seat = row["seat"]
    driver = new_match(row["board"], seat, "heuristics")
    tape = ChanceTape(row["chance"], driver, reuse_observations=True)
    policy = PlannerPolicy()
    behavior = row["lineup"].split("-")[1]
    events = {event["version"]: event for event in row["events"]}
    counts = Counter(games=1)
    last_attempt = None
    for version, actor, recorded in row["trace"]:
        view = driver.view
        ctx = view.context
        if (
            ctx.kind in TRADE_PROMPTS
            and ctx.has_rolled
            and ctx.turn_owner == view.player_id
            and not ctx.free_roads
            and ctx.turn_number != last_attempt
        ):
            last_attempt = ctx.turn_number
            event = events.pop(ctx.version, None)
            if view.player_id == seat:
                offer = policy.propose(view)
                assert offer == (TradeOffer(**event["trade"]) if event else None)
                counts["focal_proposal_opportunities"] += 1
                if offer:
                    counts["focal_offers"] += 1
                    counts["two_card_offers"] += int(sum(offer.give) == 2)
            if event:
                offer = TradeOffer(**event["trade"])
                driver.env.offer_trade(replace(offer, offer_id=f"match-{ctx.version}"))
                driver.env.observe(seat)
                view = driver.view
        assert (view.context.version, view.player_id) == (version, actor)
        expected = Action(**recorded)
        if view.context.kind == "TRADE_RESPONSE":
            action, _, _ = response(view, behavior)
        elif actor == seat:
            action = policy.act(view)
            counts["focal_actions"] += 1
        else:
            action = next(a for a in view.legal_actions if a == expected)
        assert action == expected and any(action is legal for legal in view.legal_actions)
        result = tape.step(driver, view, action)
    assert not events and result.terminated and not result.truncated
    assert result.winner == row["winner"] and tape.rolls == [tuple(roll) for roll in row["rolls"]]
    counts["focal_wins"] = int(result.winner == seat)
    return counts


def panel(path, workers):
    with gzip.open(path / "games.jsonl.gz", "rt") as stream, ProcessPoolExecutor(workers) as pool:
        rows = (row for row in map(json.loads, stream) if row["arm"] == "protected")
        counts = Counter()
        for result in pool.map(replay, rows):
            counts.update(result)
    expected = json.loads((path / "summary.json").read_text())["pooled"]["protected"]
    assert (counts["games"], counts["focal_wins"], counts["focal_offers"]) == (
        expected["games"],
        expected["wins"],
        expected["offers"],
    )
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    for name in ("knight-crossed", "knight-default"):
        print(name, json.dumps(panel(HERE / name, args.workers), sort_keys=True), flush=True)
