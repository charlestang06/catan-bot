"""Replay identical player observations and compare quotes without starting any games."""

import argparse
import gzip
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter_ns, process_time_ns

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.dynamic_market import TurnHistory
from colonist_rl.dynamic_play import dynamic_v9_player

HERE = Path(__file__).resolve().parent
STAC = HERE.parents[3] / "datasets/stac-decisions-v1/development/decisions.jsonl.gz"


def production_opportunities():
    with gzip.open(HERE / "production-prefix.jsonl.gz", "rt") as src:
        for line in src:
            row = json.loads(line)
            h = row["history"]

            def terms(prices):
                return frozenset((s, tuple(g), tuple(r)) for s, g, r in prices)

            settled = tuple(
                TradeOffer(**(t | {"give": tuple(t["give"]), "receive": tuple(t["receive"])}))
                for t in h["settled"]
            )
            yield (
                row["board"],
                view_from_dict(row["observation"]),
                TurnHistory(h["remaining"], terms(h["declined"]), settled, terms(h["attempted"])),
            )


def human_opportunities():
    by_game = defaultdict(list)
    with gzip.open(STAC, "rt") as src:
        for line in src:
            row = json.loads(line)
            view = row["observation"]["observation"]
            ctx = view["context"]
            if (
                ctx["kind"] == "PLAY_TURN"
                and ctx["has_rolled"]
                and ctx["eligible_partners"]
                and any(view["hand"])
                and any(a["kind"] == "END_TURN" for a in view["legal_actions"])
            ):
                by_game[row["game_id"]].append(row["observation"])
    rng = random.Random(7248490)
    for game, observations in by_game.items():
        for packet in rng.sample(observations, min(35, len(observations))):
            yield game, view_from_dict(packet), TurnHistory(3)


def quantiles(samples):
    return dict(zip(("p50", "p95"), np.round(np.quantile(samples, (0.5, 0.95)), 3), strict=True))


def replay(selector, opportunities):
    seats = {}
    inputs = list(opportunities)
    clock = defaultdict(list)
    records = defaultdict(list)
    counts = Counter()
    for i, (board, view, history) in enumerate(inputs):
        seat = (board, view.player_id)
        if seat not in seats:
            seats[seat] = {s: dynamic_v9_player(s) for s in (selector, "v9-discard-value")}
        quotes = {}
        # Alternate the first call so shared geometry caches do not systematically favor one side.
        order = ("v9-discard-value", selector) if i % 2 else (selector, "v9-discard-value")
        for actor in order:
            wall, cpu = perf_counter_ns(), process_time_ns()
            q = seats[seat][actor].propose_quote(view, history)
            clock[(actor, "cpu")].append((process_time_ns() - cpu) * 1e-6)
            clock[(actor, "wall")].append((perf_counter_ns() - wall) * 1e-6)
            quotes[actor] = (q.audience, q.give, q.receive) if q else None
            records[actor].append(quotes[actor])
        ladder, v9 = quotes[selector], quotes["v9-discard-value"]
        counts["ladder_quotes"] += ladder is not None
        counts["v9_quotes"] += v9 is not None
        counts["different_quotes"] += ladder != v9
        if history.remaining == 1 and v9:
            assert ladder == v9, (board, view.context.version, ladder, v9)
            counts["final_v9_quote_retained"] += 1
        counts["different_with_refusal"] += bool(history.declined) and ladder != v9
        counts["different_after_settlement"] += bool(history.settled) and ladder != v9
    return {
        "opportunities": len(inputs),
        "games": len({b for b, _, _ in inputs}),
        "slots_remaining": dict(sorted(Counter(h.remaining for _, _, h in inputs).items())),
        "with_refusals": sum(bool(h.declined) for _, _, h in inputs),
        "with_settlements": sum(bool(h.settled) for _, _, h in inputs),
        "decisions": dict(counts),
        "action_sha256": {
            label: hashlib.sha256(
                json.dumps(records[s], separators=(",", ":")).encode()
            ).hexdigest()
            for label, s in (("ladder", selector), ("v9", "v9-discard-value"))
        },
        "latency_ms": {
            f"{label}_{mode}": quantiles(clock[(s, mode)])
            for label, s in (("ladder", selector), ("v9", "v9-discard-value"))
            for mode in ("cpu", "wall")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--selector", choices=["v10-ladder", "v10", "v10-ladder-market"], default="v10-ladder"
    )
    parser.add_argument(
        "--compare",
        type=Path,
        help="require both V9 and ladder choices to match a previous receipt",
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    results = {
        name: replay(args.selector, inputs())
        for name, inputs in (
            ("production", production_opportunities),
            ("human_development", human_opportunities),
        )
    }
    if args.compare:
        expected = json.loads(args.compare.read_text())
        for name, field in results.items():
            if field["action_sha256"] != expected[name]["action_sha256"]:
                raise ValueError(f"action mismatch on {name}")
    args.output.write_text(json.dumps(results, indent=2) + "\n")
