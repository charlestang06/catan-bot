"""Check stock trajectory parity against two published controls and test the paired scorer."""

import argparse
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

import arena
import diagnostics
import score
import score_limits
import torch

BOARD = 483100000
HERE = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise ValueError(message)


def archived(path, arm):
    rows = json.loads(path.read_text())["games"]
    return next(r for r in rows if r["board_seed"] == BOARD and r["arm"] == arm)


def parity(row):
    old = archived(HERE.parent / "e2e-v9/baseline-v9.json", "v9")
    published_trace = archived(HERE.parent / "dynamic-trading/pilot-results.json", "stock")
    game = arena.e2e_game.EndToEndGame(BOARD, chance_seed=old["chance_seed"])
    for k, value in game.initial_fingerprints().items():
        check(row[k] == value == published_trace[k], "starting board or deck differs")
    native_digest = hashlib.sha256()
    grouped_digest = hashlib.sha256()
    events = []
    pending = None
    players = [arena.e2e_v9.v9_policy_class()() for _ in range(4)]
    with torch.inference_mode():
        while not game.done:
            view, offers = game.decision()
            actor, turn = view.player_id, game.turns
            n = len(view.legal_actions)
            index = game.stock_index(players[actor])
            move = offers[index - n] if index >= n else view.legal_actions[index]
            native_digest.update(repr((actor, move)).encode() + b"\n")
            game.step(index)
            if index >= n:
                check(pending is None, "overlapping native offers")
                pending = (move, arena.buying_options(view))
            elif view.context.kind == "TRADE_RESPONSE":
                offer, before = pending
                check(offer.recipient == actor, "reply addressed to wrong seat")
                accepted = move.kind == "ACCEPT_TRADE"
                after = {a.kind for a in game._view.legal_actions} & arena.PURCHASES
                entry = [
                    turn,
                    offer.proposer,
                    1,
                    [actor],
                    offer.give,
                    offer.receive,
                    [(actor, accepted)],
                    actor if accepted else None,
                    sorted(after - before) if accepted else [],
                ]
                events.append(entry)
                grouped_digest.update(repr(entry).encode() + b"\n")
                pending = None
            else:
                grouped_digest.update(repr((actor, move)).encode() + b"\n")
    native = native_digest.hexdigest()
    grouped = grouped_digest.hexdigest()
    check(native == published_trace["action_trace_sha256"], "native trajectory changed")
    check(grouped == row["action_trace_sha256"], "arena ordinary action or quote changed")
    check(json.loads(json.dumps(events)) == row["quote_journal"], "arena reply history changed")
    check(json.loads(json.dumps(game.rolls)) == row["rolls"], "arena dice changed")
    check(pending is None, "unfinished quotation")
    check(old["turns"] == row["turns"] == game.turns, "turn count changed")
    check(old["actions"] == row["versions"] == game.steps, "version count changed")
    check(old["winner"] == row["winner"] == game.winner, "winner changed")
    check(old["points"] == row["points"] == list(game.points), "scores changed")
    check(old["offers"] == len(events) == game.offer_count, "offer count changed")
    check(old["completed_trades"] == game.accept_count, "deal count changed")
    return {
        "board_seed": BOARD,
        "source": row["source"],
        "versions": game.steps,
        "turns": game.turns,
        "offers": len(events),
        "settlements": game.accept_count,
        "matching_rolls": len(game.rolls),
        "points": row["points"],
        "official_winner": game.winner,
        "published_and_replayed_native_action_sha256": native,
        "replayed_and_new_arena_action_sha256": grouped,
    }


def test_schedule():
    assignments = [arena.assignment(i, 497620000, "stock") for i in range(512)]
    counts = Counter((r["field"], r["focal"], r["profile"]) for r in assignments)
    check(len(counts) == 32 and set(counts.values()) == {16}, "seat/profile/field imbalance")
    for stock in assignments:
        dynamic = arena.assignment(stock["index"], 497620000, "dynamic")
        roster = list(stock["roster"])
        roster[stock["focal"]] = "dynamic"
        check({**stock, "arm": "dynamic", "roster": roster} == dynamic, "opponents changed")
    return {"physical_boards": len(assignments), "strata": len(counts), "boards_per_stratum": 16}


def test_score(row):
    score.validate_journal(row)
    broken = deepcopy(row)
    broken["quote_journal"][0][2] += 1
    try:
        score.validate_journal(broken)
    except ValueError:
        pass
    else:
        raise ValueError("scorer failed to catch an invalid proposal ordinal")
    # Eight resolved pairs with two gains and one loss, plus one censored pair.
    outcomes = [(1, 0), (2, 0), (0, 1), (0, 0), (0, 0), (1, 2), (2, 1), (1, 1), (None, 0)]
    pairs = []
    for a, b in outcomes:
        pairs.append(
            tuple(
                {**row, "arm": arm, "winner": w, "censored": w is None}
                for arm, w in zip(score.ARMS, (a, b), strict=True)
            )
        )
    calculated = score.summarize(pairs)
    check(calculated["matched_gains"] == 2, "wrong number of resolved gains")
    check(calculated["matched_losses"] == 1, "wrong number of resolved losses")
    check(calculated["metrics"]["win"]["stock_total"] == 3, "wrong stock win count")
    check(calculated["metrics"]["win"]["dynamic_total"] == 5, "wrong dynamic win count")
    check(calculated["win_difference_range_if_censored"] == [1 / 9, 2 / 9], "wrong cap bounds")
    check(score.exact_sign(0, 0) == 1 and score.exact_sign(5, 0) == 0.0625, "wrong p-value")
    w = score.weights(pairs)
    check((w.sum(axis=1) == len(pairs)).all(), "bootstrap weight mismatch")
    diagnostics.audit_scores(
        {"overall": pairs},
        {
            "overall": calculated,
            "bootstrap_seed": score.RNG_SEED,
            "bootstrap_resamples": score.BOOTSTRAPS,
        },
    )
    return {"synthetic_pairs": len(pairs), "bootstrap_resamples_checked": len(w)}


def test_turn_receipts():
    wood = [1, 0, 0, 0, 0]
    mixed = [0, 1, 0, 0, 1]
    row = {
        "focal": 0,
        "board_seed": 100,
        "profile": "proposer_selects",
        "field": "v9",
        "quote_journal": [
            [7, 0, 1, [1, 2], wood, mixed, [[1, True], [2, True]], 2, ["BUILD_CITY"]],
            [7, 0, 2, [1, 3], mixed, wood, [[1, False], [3, True]], 3, []],
            [7, 0, 3, [1], mixed, wood, [[1, False]], None, []],
            [8, 1, 1, [0], wood, mixed, [[0, True]], 0, []],
            [8, 1, 2, [0], mixed, wood, [[0, True]], 0, []],
        ],
    }
    receipts = diagnostics.Receipts()
    receipts.record(row)
    result = receipts.report()
    check(result["audience_size"]["2"]["settlements"] == 2, "audience attribution")
    check(result["proposer_selection"]["selected_after_first_willing"] == 1, "confirmation history")
    check(
        result["focal_proposer_turns"]["turns_settling_with_two_or_more_distinct_partners"] == 1,
        "distinct buyers",
    )
    check(
        result["focal_as_recipient"]["turns_accepting_at_least_two_settled_deals"] == 1,
        "incoming deals",
    )
    check(result["turns_by_number_of_quotes_then_settlements"]["3"]["2"] == 1, "per-turn count")
    check(result["requested_card_composition"]["two_distinct_resources"]["settlements"] == 1, "mix")
    check(receipts.example["quotes"][2]["settled_with"] is None, "example missing decline")
    return {"synthetic_turns": 2, "synthetic_journal_entries": len(row["quote_journal"])}


def test_restrictions(control):
    full = {**control, "roster": ["dynamic", "stock", "stock", "stock"], "arm": "dynamic"}
    hashes = {"dynamic_trade_policy.py": "restricted-test-policy"}
    expected = {**full["source"], "files": {**full["source"]["files"], **hashes}}
    for variant in score_limits.VARIANTS:
        restricted = {**full, "source": expected}
        check(
            score_limits.verify_comparison(full, restricted, variant, hashes) == len(full["rolls"]),
            "matched restriction rejected",
        )
        broken = deepcopy(restricted)
        event = next(e for e in broken["quote_journal"] if e[1] == full["focal"])
        if variant == "first_invited":
            event[3].append(next(s for s in range(4) if s != event[1] and s not in event[3]))
        elif variant == "one_submission":
            event[2] = 2
        elif variant == "one_requested_card":
            event[5] = [v * 2 for v in event[5]]
        try:
            score_limits.verify_comparison(full, broken, variant, hashes)
        except ValueError as exc:
            check("violated its registered restriction" in str(exc), "wrong restriction failure")
        else:
            raise ValueError("scorer missed a violated registered restriction")
    compare = score_limits.compare([(full, full)])
    check(
        all(v["difference_per_game"] == 0 for v in compare["metrics"].values()),
        "false ablation difference",
    )
    return {"synthetic_restrictions_verified": len(score_limits.VARIANTS)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arena-row", type=Path, help="reuse the specified archived-board control")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    arena.setup_worker()
    frozen = arena.source(HERE, False)
    job = arena.assignment(0, BOARD, "stock")
    row = (
        arena.read(args.arena_row)
        if args.arena_row
        else json.loads(json.dumps(arena.play(job, HERE, frozen)))
    )
    check(row["source"] == frozen, "runner or release mismatch in parity control")
    report = {
        "stock_parity": parity(row),
        "assignments": test_schedule(),
        "paired_scorer": test_score(row),
        "turn_receipt_diagnostics": test_turn_receipts(),
        "ablation_audit": test_restrictions(row),
    }
    output = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.write_text(output)
    else:
        print(output, end="")
