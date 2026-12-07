"""Score the pinned four-policy common table from verified game receipts."""

import argparse
import json
from collections import Counter
from itertools import combinations, permutations
from pathlib import Path
from random import Random

from read_panel import report

from colonist_rl.v9_research import digest, read


def score(runs, cache):
    winners = Counter()
    boards = set()
    seat_orders = Counter()
    blocks = {}
    unresolved = 0
    source = None
    receipts = []
    for run in runs:
        manifest = read(run / "manifest.json")
        spec = manifest["spec"]
        identity = digest(manifest["identity"])
        if source is None:
            source = identity
        elif source != identity:
            raise ValueError("common-table lineups used different runtimes")
        if (
            spec["role"] != "confirmation" or spec["max_game_steps"] != 4000
            or spec.get("market_rules") != "counteroffers-v1"
            or spec.get("clockwise_trade_replies") is not True
        ):
            raise ValueError("common-table rules or limits differ from the frozen protocol")
        focal = spec["arms"][spec["reference"]]
        order = (focal, *spec["opponent_lineup"])
        if order in blocks or len(set(order)) != 4 or len(spec["arms"]) != 1:
            raise ValueError("duplicate lineup or invalid common-table assignment")
        if len(spec["boards"]) != 2 or boards.intersection(spec["boards"]):
            raise ValueError("each lineup requires two distinct boards")
        boards.update(spec["boards"])
        blocks[order] = []
        verified = report(run, cache)
        receipts.append({
            "manifest_sha256": digest(manifest),
            "opponent_order": list(order[1:]),
            "artifacts": verified["artifacts"],
            "games": verified["games"],
        })
        for games in verified["games"].values():
            board = Counter()
            for game in games:
                seat = game["seat"]
                table = tuple(order[(i - seat) % 4] for i in range(4))
                seat_orders[table] += 1
                winner = game["winner"]
                if not game["terminated"] or game["truncated"] or winner not in range(4):
                    unresolved += 1
                    continue
                if game["won"] != (winner == seat):
                    raise ValueError("focal and absolute winner disagree")
                board[table[winner]] += 1
            blocks[order].append(board)
            winners.update(board)
    policies = sorted(next(iter(blocks)))
    if seat_orders != Counter({table: 2 for table in permutations(policies)}):
        raise ValueError("missing or imbalanced seat permutations")

    intervals = {}
    leaders = set(policies) if not unresolved else set()
    for left, right in combinations(policies, 2):
        if unresolved:
            break
        strata = [[board[left] - board[right] for board in group] for group in blocks.values()]
        rng = Random(917406)
        samples = sorted(
            sum(sum(rng.choices(stratum, k=2)) for stratum in strata) / 48
            for _ in range(30_000)
        )
        low, high = samples[124], samples[29874]
        intervals[f"{left} / {right}"] = [low, high]
        if low <= 0:
            leaders.discard(left)
        if high >= 0:
            leaders.discard(right)
    return {
        "games": 48,
        "runtime_identity_sha256": source,
        "receipts": receipts,
        "unresolved": unresolved,
        "wins": {policy: winners[policy] for policy in policies},
        "paired_win_rate_intervals_familywise_95_percent": intervals,
        "sole_leader": next(iter(leaders)) if len(leaders) == 1 else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs=6)
    parser.add_argument("--cache", type=Path, default=Path("runs/research-cache"))
    args = parser.parse_args()
    print(json.dumps(score(args.runs, args.cache), indent=2))
