"""Validate every scheduled game and estimate paired differences on physical boards."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from math import comb
from pathlib import Path

import numpy as np

# Keep scoring runnable without loading V9 or Torch.
FIELDS = ("v9", "dynamic", "tournament", "mixed")
ARMS = ("stock", "dynamic")
PURCHASES = ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD")
QUOTE_METRICS = (
    "offers",
    "invited",
    "replies",
    "willing",
    "deals",
    "incoming_replies",
    "incoming_willing",
    "incoming_deals",
    "followups",
    "accepted_followups",
    "multi_deal_turns",
    "multi_recipient",
    "broadcast",
    "bundle_request",
    "deals_unlocking_purchase",
)
METRICS = (
    *QUOTE_METRICS,
    "purchases_after_deal",
    "bank_exchanges",
    "purchases",
    *PURCHASES,
)
BOOTSTRAPS = 20000
RNG_SEED = 203847


def validate_journal(row):
    seen = Counter()
    deals = Counter()
    metrics = [Counter() for _ in range(4)]
    for turn, owner, ordinal, seats, give, get, replies, paid, unlocked in row["quote_journal"]:
        seen[turn] += 1
        dynamic = row["roster"][owner] == "dynamic"
        if not (
            ordinal == seen[turn] <= (3 if dynamic else 1)
            and (len(seats) == 1 or dynamic)
            and 1 <= len(seats) <= 3
            and owner not in seats
            and len(set(seats)) == len(seats)
            and set(seats) <= set(range(4))
            and len(give) == len(get) == 5
            and all(type(n) is int and n >= 0 for n in (*give, *get))
            and all(not (g and r) for g, r in zip(give, get, strict=True))
            and 1 <= sum(give) <= 2
            and 1 <= sum(get) <= (2 if dynamic else 1)
        ):
            raise ValueError("invalid quotation")
        if not (
            1 <= len(replies) <= len(seats)
            and len({s for s, _ in replies}) == len(replies)
            and all(s in seats and type(w) is bool for s, w in replies)
        ):
            raise ValueError("invalid reply record")
        yes = [s for s, willing in replies if willing]
        if row["profile"] == "first_accept":
            if (
                yes
                and (paid != yes[0] or replies[-1] != [paid, True] or len(yes) != 1)
                or not yes
                and (paid is not None or len(replies) != len(seats))
            ):
                raise ValueError("invalid first-accept result")
        elif len(replies) != len(seats):
            raise ValueError("confirmed offer omitted recipient")
        if paid is not None and paid not in yes:
            raise ValueError("no willing partner for settlement")
        if paid is None and unlocked or not set(unlocked).issubset(PURCHASES):
            raise ValueError("invalid purchase unlock")
        m = metrics[owner]
        m["offers"] += 1
        m["followups"] += ordinal > 1
        m["invited"] += len(seats)
        m["multi_recipient"] += len(seats) > 1
        m["broadcast"] += len(seats) == 3
        m["bundle_request"] += sum(get) > 1
        m["replies"] += len(replies)
        m["willing"] += len(yes)
        for seat, willing in replies:
            metrics[seat]["incoming_replies"] += 1
            metrics[seat]["incoming_willing"] += willing
        if paid is not None:
            m["deals"] += 1
            m["accepted_followups"] += ordinal > 1
            m["deals_unlocking_purchase"] += bool(unlocked)
            metrics[paid]["incoming_deals"] += 1
            deals[turn] += 1
            m["multi_deal_turns"] += deals[turn] == 2
    for metrics_row, seat_counts in zip(metrics, row["seats"], strict=True):
        for name in QUOTE_METRICS:
            if metrics_row[name] != seat_counts.get(name, 0):
                raise ValueError("statistics disagree with negotiation journal")
        if sum(seat_counts.get(k, 0) for k in PURCHASES) != seat_counts.get("purchases", 0):
            raise ValueError("purchase counts disagree")


def scheduled_rows(source, boards):
    if source.is_dir():
        for i in range(boards):
            for arm in ARMS:
                with gzip.open(source / f"{i:04d}-{arm}.json.gz", "rt") as f:
                    yield json.load(f)
    else:
        with gzip.open(source, "rt") as f:
            for line in f:
                yield json.loads(line)


def validate_series(source, board_start, boards):
    all_rows = []
    common_sources = {}
    hashes = set()
    matched_rolls = 0
    rows = scheduled_rows(source, boards)
    for i in range(boards):
        pair = []
        for arm in ARMS:
            row = next(rows, None)
            if row is None:
                raise ValueError(f"missing scheduled game {i}/{arm}")
            seat = (i // 4) % 4
            field = FIELDS[i % 4]
            rivals = {
                "v9": ["stock"] * 3,
                "dynamic": ["dynamic"] * 3,
                "tournament": ["tournament"] * 3,
                "mixed": ["stock", "strict", "permissive"],
            }[field]
            roster = [None] * 4
            roster[seat] = arm
            for j in range(3):
                roster[(seat + j + 1) % 4] = rivals[(j + i // 32) % 3]
            want = {
                "index": i,
                "board_seed": board_start + i,
                "arm": arm,
                "chance_seed": 4 * (board_start + i) + seat,
                "focal": seat,
                "field": field,
                "roster": roster,
                "profile": ("first_accept", "proposer_selects")[(i // 16) % 2],
            }
            if any(row[k] != v for k, v in want.items()):
                raise ValueError(f"unexpected assignment {i}/{arm}")
            if (
                (row["winner"] is None) != bool(row["censored"])
                or row["winner"] is not None
                and row["points"][row["winner"]] < 10
            ):
                raise ValueError("winner contradicts terminal observation")
            components = dict(row["source"]["files"])
            components["release"] = row["source"]["release"]
            components["engine"] = row["source"]["engine"]
            for name, value in components.items():
                if common_sources.setdefault(name, value) != value:
                    raise ValueError(f"mixed version of {name}")
            if ("dynamic" in roster) != (
                {"dynamic_market.py", "dynamic_trade_policy.py"} <= components.keys()
            ):
                raise ValueError("candidate fingerprint missing or unexpected")
            if len(dict(row["rolls"])) != len(row["rolls"]):
                raise ValueError("multiple dice rolls reported for one turn")
            validate_journal(row)
            pair.append(row)
        left, right = pair
        for name in ("initial_board_sha256", "initial_deck_sha256"):
            if left[name] != right[name]:
                raise ValueError("unmatched initial state")
        if left["initial_board_sha256"] in hashes:
            raise ValueError("duplicate physical board")
        hashes.add(left["initial_board_sha256"])
        lroll, rroll = (dict(r["rolls"]) for r in pair)
        common = lroll.keys() & rroll.keys()
        if not common or any(lroll[t] != rroll[t] for t in common):
            raise ValueError("unmatched dice")
        matched_rolls += len(common)
        all_rows.append(pair)
    if next(rows, None) is not None:
        raise ValueError("unexpected extra games in archive")
    return all_rows, common_sources, matched_rolls


def exact_sign(gains, losses):
    n = gains + losses
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(gains, losses) + 1)) / 2**n)


def weights(pairs):
    strata = defaultdict(list)
    for i, (row, _) in enumerate(pairs):
        strata[row["field"], row["focal"], row["profile"]].append(i)
    rng = np.random.default_rng(RNG_SEED)
    result = np.empty((BOOTSTRAPS, len(pairs)), dtype=np.int16)
    for indices in strata.values():
        n = len(indices)
        result[:, indices] = rng.multinomial(n, np.ones(n) / n, size=BOOTSTRAPS)
    return result


def summarize(pairs):
    columns = ("win", "points", *METRICS)
    values = []
    own_timing = {}
    for arm, rows in zip(ARMS, zip(*pairs, strict=True), strict=True):
        records = []
        for r in rows:
            counts = r["seats"][r["focal"]]
            records.append(
                [
                    int(r["winner"] == r["focal"]),
                    r["points"][r["focal"]],
                    *(counts.get(k, 0) for k in METRICS),
                ]
            )
        values.append(np.asarray(records, dtype=np.int64))
        own_timing[arm] = {}
        for category in ("ordinary", "quote"):
            times = [r["focal_timing"][category] for r in rows if category in r["focal_timing"]]
            if times:
                calls = sum(t["calls"] for t in times)
                own_timing[arm][category] = {
                    "calls": calls,
                    "mean_ms_per_call": sum(t["total_ns"] for t in times) / calls / 1e6,
                    "median_game_p95_ms": float(np.median([t["p95_ns"] for t in times])) / 1e6,
                }
    stock, dynamic = values
    delta = dynamic - stock
    samples = weights(pairs).astype(np.float64) @ delta.astype(np.float64) / len(pairs)
    intervals = np.quantile(samples, [0.025, 0.975], axis=0)
    measures = {}
    for j, name in enumerate(columns):
        measures[name] = {
            "stock_total": int(stock[:, j].sum()),
            "dynamic_total": int(dynamic[:, j].sum()),
            "stock_per_game": float(stock[:, j].mean()),
            "dynamic_per_game": float(dynamic[:, j].mean()),
            "difference_per_game": float(delta[:, j].mean()),
            "paired_95": intervals[:, j].tolist(),
        }
    finished = np.array([not (a["censored"] or b["censored"]) for a, b in pairs])
    gains = int((delta[finished, 0] == 1).sum())
    losses = int((delta[finished, 0] == -1).sum())
    censored = [sum(p[i]["censored"] for p in pairs) for i in range(2)]
    observed = float(delta[:, 0].mean())
    return {
        "pairs": len(pairs),
        "matched_gains": gains,
        "matched_losses": losses,
        "exact_two_sided_p_on_resolved_pairs": exact_sign(gains, losses),
        "stock_censored": censored[0],
        "dynamic_censored": censored[1],
        "win_difference_range_if_censored": [
            observed - censored[0] / len(pairs),
            observed + censored[1] / len(pairs),
        ],
        "metrics": measures,
        "latency": own_timing,
    }


def score(input_dir, board_start, boards):
    pairs, components, matching = validate_series(input_dir, board_start, boards)
    all_groups = {}
    for k in ("field", "profile"):
        all_groups[k] = {
            key: summarize([p for p in pairs if p[0][k] == key])
            for key in sorted({p[0][k] for p in pairs})
        }
    return pairs, {
        "format": "dynamic-market-arena-1",
        "board_start": board_start,
        "boards": boards,
        "games": 2 * boards,
        "matching_initial_boards_and_decks": boards,
        "matching_dice_on_common_turns": matching,
        "source": components,
        "score_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "bootstrap_resamples": BOOTSTRAPS,
        "bootstrap_seed": RNG_SEED,
        "overall": summarize(pairs),
        **all_groups,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path, required=True, help="game directory or JSONL.gz archive"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, help="complete row JSONL, gzip compressed")
    parser.add_argument("--board-start", type=int, default=497620000)
    parser.add_argument("--boards", type=int, default=512)
    args = parser.parse_args()
    pairs, result = score(args.input, args.board_start, args.boards)
    if args.archive:
        with (
            args.archive.open("wb") as f,
            gzip.GzipFile(fileobj=f, mode="wb", filename="", mtime=0) as z,
        ):
            for pair in pairs:
                for row in pair:
                    z.write(json.dumps(row, separators=(",", ":"), sort_keys=True).encode() + b"\n")
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
