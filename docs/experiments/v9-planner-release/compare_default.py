"""Replay two fresh, four-seat board blocks through the public dynamic planner presets."""

import argparse
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from multiprocessing import get_context

from check_default import CONTROL, HERE, digest, replay

from tools.fast_paired_study import _configure_worker, _single_thread_environment

FIELDS = {
    947040000: (CONTROL, CONTROL, CONTROL),
    947040001: (CONTROL, "heuristic", "greedy_no_trade"),
}
ARMS = (CONTROL, "v9")


def block(job):
    seed, arm = job
    details = []
    timeline, rolls = [], []
    market_index = 0
    board = deck = None

    def observe(driver, view, action, result, market_count):
        nonlocal board, deck, market_index
        if board is None:
            if view.context.kind != "BUILD_INITIAL_SETTLEMENT":
                raise ValueError("expected the opening settlement before any card draws")
            board = digest(asdict(view.board))
            deck = digest(driver.env.game.state.development_listdeck)
        history = driver.market.history
        timeline.extend(("MARKET", asdict(e)) for e in history[market_index:market_count])
        timeline.append(
            (view.context.kind, [view.context.turn_number, view.player_id, asdict(action)])
        )
        timeline.extend(("MARKET", asdict(e)) for e in history[market_count:])
        market_index = len(history)
        if action.kind == "ROLL":
            die = next(
                e.count for e in reversed(result.observation.events) if e.kind == "DICE_ROLL"
            )
            rolls.append((view.context.turn_number, die))
        if not result.terminated:
            return
        seat = driver.learner
        details.append(
            {
                "board_sha256": board,
                "deck_sha256": deck,
                "chance_seed": driver.chance_seed,
                "rolls": dict(rolls),
                "steals_by_turn": dict(driver.steals),
                "focal_posted_quotes": sum(
                    e.kind == "posted" and e.quote.proposer == seat for e in history
                ),
                "focal_settled_quotes": sum(
                    e.kind == "settled" and e.quote.proposer == seat for e in history
                ),
                **driver.market_metrics(),
                "timeline": timeline.copy(),
            }
        )
        timeline.clear()
        rolls.clear()
        market_index = 0
        board = deck = None

    games = replay(seed, FIELDS[seed], candidate=arm, observe=observe)
    return [{**game, **detail} for game, detail in zip(games, details, strict=True)]


def paired(seeds):
    rows, differences = [], []
    for seed, old, new in seeds:
        for seat, (control, promoted) in enumerate(zip(old, new, strict=True)):
            if control["candidate_identity"] == promoted["candidate_identity"]:
                raise ValueError("the two aliases report the same focal planner")
            for key in (
                "board_sha256",
                "deck_sha256",
                "chance_seed",
                "focal_seat",
                "opponents",
                "opponent_identities",
            ):
                if control[key] != promoted[key]:
                    raise ValueError(f"mismatched {key} on {seed}, seat {seat}")
            left, right = control.pop("timeline"), promoted.pop("timeline")
            first = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), None)
            if first is None and len(left) != len(right):
                raise ValueError("terminal histories share a strict prefix")
            old_rolls, new_rolls = control.pop("rolls"), promoted.pop("rolls")
            turns = sorted(old_rolls.keys() & new_rolls.keys())
            if any(old_rolls[t] != new_rolls[t] for t in turns):
                raise ValueError(f"mismatched dice on {seed}, seat {seat}")
            common_steals = Counter(control.pop("steals_by_turn")) & Counter(
                promoted.pop("steals_by_turn")
            )
            differences.append(
                {
                    "seed": seed,
                    "focal_seat": seat,
                    "shared_dice_turns": len(turns),
                    "shared_dice_sha256": digest([(t, old_rolls[t]) for t in turns]),
                    "shared_steal_rng_coordinates": sum(common_steals.values()),
                    "first_difference": None
                    if first is None
                    else {
                        "prior_event_count": first,
                        "prior_events_sha256": digest(left[:first]),
                        "control": left[first],
                        "promoted": right[first],
                    },
                }
            )
            rows.extend(({"arm": CONTROL, **control}, {"arm": "v9", **promoted}))
    metrics = (
        "focal_posted_quotes",
        "focal_settled_quotes",
        "focal_multi_recipient_offers",
        "focal_broadcast_offers",
        "focal_followup_offers",
        "focal_multi_deal_turns",
    )
    totals = {}
    for arm in ARMS:
        games = [r for r in rows if r["arm"] == arm]
        totals[arm] = {
            "games": len(games),
            "focal_wins": sum(r["winner"] == r["focal_seat"] for r in games),
            **{metric: sum(r[metric] for r in games) for metric in metrics},
        }
    return {"totals": totals, "paired_assignments": differences, "games": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--check", action="store_true", help="compare every field with the archived run"
    )
    args = parser.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "917406" or args.workers < 1:
        parser.error("start Python with PYTHONHASHSEED=917406 and use a positive worker count")
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(
            max_workers=args.workers, initializer=_configure_worker, mp_context=get_context("spawn")
        ) as pool,
    ):
        blocks = pool.map(block, ((seed, arm) for seed in FIELDS for arm in ARMS))
        result = paired((seed, next(blocks), next(blocks)) for seed in FIELDS)
    path = HERE / "results" / "dynamic-default-comparison.json"
    if args.check:
        if json.loads(json.dumps(result)) != json.loads(path.read_bytes()):
            raise ValueError("paired records differ from the published run")
        print("Verified both complete four-seat blocks and their market histories.")
    else:
        path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result["totals"], indent=2))
