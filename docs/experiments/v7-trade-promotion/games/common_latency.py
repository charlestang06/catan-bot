"""Measure all three proposal methods on identical warmed v7 development states."""

from itertools import permutations
import json
from time import perf_counter_ns

import numpy as np
from freeze import HERE
from run import ARMS, BOARDS, candidate_module, checked_lock, simulate, terms
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner


def benchmark():
    candidate = candidate_module().CandidatePlanner
    methods = dict(default=PlannerPolicy.propose, learned=LearnedTradePlanner.propose,
                   candidate=candidate.propose)
    orders = tuple(permutations(ARMS))
    rows = []
    for b, spec in BOARDS.items():
        if spec["panel"] != "development":
            continue
        board = int(b)
        seat = ((board - 199201000) // 2) % 4
        slot = next(s for s in spec["slots"] if s["seat"] == seat)

        def observe(view, focal, window):
            # All pricing calls are side-effect-free on the warmed candidate's policy memory.
            prices = {arm: terms(method(view=view, self=focal)) for arm, method in methods.items()}
            assert prices["candidate"] == window["sent"] and prices["default"] == window["protected"]
            order = orders[len(rows) % len(orders)]
            ms = {arm: [] for arm in ARMS}
            for shift in range(3):
                for arm in (*order[shift:], *order[:shift]):
                    start = perf_counter_ns()
                    offer = methods[arm](focal, view)
                    ms[arm].append((perf_counter_ns() - start) / 1e6)
                    assert terms(offer) == prices[arm]
            rows.append(dict(board=board, seat=seat, turn=window["turn"],
                             fallback=prices["learned"] is not None and prices["default"] is None,
                             ms={arm:float(np.median(times)) for arm,times in ms.items()}))

        saved = simulate(board, slot, "candidate", observe_window=observe)
        from run import cache_path, read
        original = read(cache_path(board, seat, "candidate"))["run"]
        assert original["trace"] == saved["trace"] and original["winner"] == saved["winner"]
    stats = {}
    for group, vals in (("all", rows), ("guarded_learned_offer", [r for r in rows if r["fallback"]])):
        stats[group] = {arm: dict(zip(("p50_ms","p95_ms"),
                                      np.quantile([r["ms"][arm] for r in vals], [0.5,0.95]).tolist()))
                        for arm in ARMS}
        stats[group]["windows"] = len(vals)
    result = dict(boards=16, observations=len(rows), repetitions=3, locks={a:checked_lock(a) for a in ARMS},
                  input_policy="candidate", stats=stats, per_window=rows)
    (HERE / "development/common-latency.json").write_text(json.dumps(result, indent=2) + "\n")
    print(stats, flush=True)


if __name__ == "__main__":
    benchmark()
