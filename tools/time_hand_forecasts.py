"""Time the frozen trackers on identical held-out public histories (no gameplay)."""

import argparse
import gc
import hashlib
import json
import platform
import sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace

import numpy as np

from colonist_rl import beliefs
from colonist_rl.board import RulesConfig
from colonist_rl.contracts import ZERO
from colonist_rl.hand_forecast import ForecastLedger, supplies, utility
from colonist_rl.hand_forecast_benchmark import BASKETS, VARIANTS, apply, paired_interval
from colonist_rl.planner.v9_trade import _sample_hands
from colonist_rl.v9_research import read

STUDY = Path('docs/experiments/opponent-hand-forecast')
CACHE = Path('runs/hand-forecast-cache')
PROBES = np.asarray(BASKETS)
RULES = RulesConfig.standard()


def bounded_batch(view, others):
    """Fresh production samples, marginal resource means, probe probabilities and union."""
    hands = [_sample_hands(view, p) for p in others]
    arrays = [np.asarray(samples) for samples in hands]
    probabilities = np.stack([
        (a[:, None, :] >= PROBES).all(axis=-1).mean(axis=0) for a in arrays
    ])
    means = np.stack([a.mean(axis=0) for a in arrays])
    return hands, (probabilities, 1 - (1 - probabilities).prod(axis=0), means)


def joint_batch(ledger, others):
    """The same outputs from the weighted joint posterior, including array construction."""
    possible = np.asarray(ledger._states)[:, others, :]
    weights = np.asarray(ledger.weights)
    supply = (possible[:, :, None, :] >= PROBES).all(axis=-1)
    probabilities = np.einsum('p,pob->ob', weights, supply)
    union = np.einsum('p,pb->b', weights, supply.any(axis=1))
    means = np.einsum('p,por->or', weights, possible)
    return probabilities, union, means


def clear_caches():
    # Start each arm with the same cache state; repeat visits within a game are warm.
    for fn in (beliefs._within_bounds, beliefs._shift_hand, beliefs.BeliefLedger._tighten, utility):
        fn.cache_clear()
    gc.collect()


def time_game(tape, arm, repetition):
    clear_caches()
    timings = defaultdict(list)
    start = perf_counter_ns()
    trackers = [ForecastLedger(known_hands=dict.fromkeys(range(4), ZERO), player_count=4,
                               seed=tape['board'] + q, **VARIANTS[arm]) for q in range(4)]
    timings['init_four_observers'].append(perf_counter_ns() - start)
    goals = None
    for index, row in enumerate(tape['rows']):
        if 'goals' in row:
            goals = tuple(tuple((tuple(c), w) for c, w in g) for g in row['goals'])
            players = [SimpleNamespace(player_id=p, resource_count=n) for p, n in enumerate(row['totals'])]
        for observer, ledger in enumerate(trackers):
            start = perf_counter_ns()
            apply(ledger, row, observer, goals)
            timings['update'].append(perf_counter_ns() - start)
            if 'goals' not in row:
                continue
            # Public tuples stand in for shared game context, which both traders already have.
            view = SimpleNamespace(rules=RULES, players=players, hand=row['own'][observer],
                                   player_id=observer)
            start = perf_counter_ns()
            view.beliefs = ledger.summaries()
            timings['summaries'].append(perf_counter_ns() - start)
            others = [p for p in range(4) if p != observer]
            target = others[index % 3]
            basket = BASKETS[(index + observer) % len(BASKETS)]
            # Reverse the order within a frame across repetitions to balance CPU cache warmth.
            workloads = ('single', 'batch') if (index + repetition) % 2 else ('batch', 'single')
            for workload in workloads:
                start = perf_counter_ns()
                if workload == 'single':
                    if arm == 'all':
                        ledger.predict([target], basket)
                    else:
                        samples = _sample_hands(view, target)
                        sum(supplies(h, basket) for h in samples) / len(samples)
                elif arm == 'all':
                    joint_batch(ledger, others)
                else:
                    hands, _ = bounded_batch(view, others)
                timings[workload].append(perf_counter_ns() - start)
                if workload == 'batch' and arm == 'production8' and repetition == 0:
                    references = row['bounded'][observer]
                    if any([list(h) for h in samples] != references[str(p)]
                           for p, samples in zip(others, hands, strict=True)):
                        raise ValueError('stock hand samples differ from original production call')
    return timings


def describe(durations):
    ms = np.asarray(durations) / 1_000_000
    return {'count': len(ms), 'mean_ms': ms.mean(), 'p50_ms': np.median(ms),
            'p95_ms': np.quantile(ms, .95), 'p99_ms': np.quantile(ms, .99)}


def measure(panel, cache):
    artifact_ids = read(panel / 'results.json')['artifacts']
    boards = sorted({int(k.rsplit('/', 1)[1]) for k in artifact_ids})
    pooled = {a: defaultdict(list) for a in ('production8', 'all')}
    paired = []
    for index, board in enumerate(boards):
        key = artifact_ids[f'history/{board}']
        block = read(cache / (key + '.json'))
        seat = index % 4
        game_index = next(i for i, r in enumerate(block['rows']) if r['seat'] == seat)
        tape = block['forecast_tapes'][game_index]
        summaries = {a: [] for a in pooled}
        for repetition in range(2):
            arms = list(pooled) if (index + repetition) % 2 == 0 else list(reversed(pooled))
            for arm in arms:
                measured = time_game(tape, arm, repetition)
                amortized = {mode: sum(sum(measured[group]) for group in ('init_four_observers', 'update', 'summaries', mode)) / len(measured[mode]) / 1e6 for mode in ('single', 'batch')}
                for group, ns in measured.items():
                    pooled[arm][group].extend(ns)
                summaries[arm].append({'amortized_ms': amortized,
                                       'mean_ms': {k: np.mean(ns) / 1e6 for k, ns in measured.items()}})
        paired.append({'board': board, 'seat': seat, 'block': key, 'repetitions': summaries})
        print(f'Measured {len(paired)}/{len(boards)} boards.', flush=True)
    differences = {}
    for metric in ('update', 'summaries', 'single', 'batch', 'amortized_single', 'amortized_batch'):
        per_board = []
        for b in paired:
            rep = b['repetitions']
            mode = metric.removeprefix('amortized_')
            field = 'amortized_ms' if metric.startswith('amortized_') else 'mean_ms'
            per_board.append(np.mean([r[field][mode] for r in rep['all']])
                             - np.mean([r[field][mode] for r in rep['production8']]))
        differences[metric] = paired_interval(per_board)
    return {'units': 'milliseconds', 'runtime': {'system': platform.platform(), 'python': sys.version,
                                                'numpy': np.__version__},
            'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'method': 'One entire complete seat game per ordered confirmation board, cycling seats 0 to 3. All four observer streams, two repeats in opposite order, one serial process. Intra-game caches warm naturally. Timed updates include all public transitions. Timed queries use each sampled frame. The single workload uses one named player and one fixed basket. Batch queries all 25 fixed baskets, three named players, their union and resource means. Both arms rebuild hand representations; the stock sampler calls are verified against the saved tape. Amortized values charge initialization, all updates and formation of one common public belief summary per sampled observer, divided by that game’s number of queries. Public game geometry, heuristic goals, view decoding, game actions and model inference are outside these measurements.',
            'pooled': {arm: {k: describe(ns) for k, ns in sub.items()} for arm, sub in pooled.items()},
            'paired_board_differences_ms': differences, 'boards': paired}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--panel', type=Path, default=STUDY / 'confirmation-panel')
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, default=STUDY / 'latency.json')
    args = parser.parse_args()
    report = measure(args.panel, args.cache)
    args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
