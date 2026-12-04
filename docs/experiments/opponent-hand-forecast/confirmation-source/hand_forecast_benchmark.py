"""Replay frozen observer tapes and compare hand forecasts without changing play.

python -m colonist_rl.hand_forecast_benchmark --panel PATH --cache PATH --output PATH
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from .contracts import RESOURCES
from .hand_forecast import ForecastLedger, supplies
from .incoming_trade_risk import _bounded_hands
from .v9_research import digest, read

BASKETS = tuple(tuple(int(i == r) * n for i in range(5))
                for n in (1, 2, 3) for r in range(5)) + tuple(
                    tuple(int(i in pair) for i in range(5)) for pair in combinations(range(5), 2))
VARIANTS = {
    'production8': {}, 'joint': {}, 'disclosure8': {'disclosure': True},
    'disclosure_joint': {'disclosure': True}, 'strategic_joint': {'strategic': True},
    'behavior_joint': {'behavior': True},
    'disclosure_strategic': {'disclosure': True, 'strategic': True},
    'disclosure_behavior': {'disclosure': True, 'behavior': True},
    'all': {'disclosure': True, 'strategic': True, 'behavior': True},
}


def bounded(ledger, observer, player, own):
    beliefs = {b.player_id: b for b in ledger.summaries()}
    b = beliefs[player]
    upper = tuple(min(19 - own[r] - sum(v.lower[r] for p, v in beliefs.items()
                                       if p not in (observer, player)), b.upper[r])
                  for r in range(5))
    hands = _bounded_hands(b.lower, upper, ledger._totals[ledger._index(player)])
    n = min(8, len(hands))
    return [hands[(2 * i + 1) * len(hands) // (2 * n)] for i in range(n)]


def apply(ledger, row, observer, goals):
    for e in row['events'][observer]:
        kind = e['kind']
        if kind == 'STEAL':
            ledger.random_draw(e['recipient'], e['actor'], e['resource'])
        elif kind == 'DISCARD':
            if e['resource'] is None:
                ledger.hidden_discard(e['actor'], e['count'], goals[e['actor']])
            else:
                ledger.discard(e['actor'], e['count'],
                               tuple(e['count'] * int(r == e['resource']) for r in RESOURCES))
        elif any(e['give']) or any(e['receive']):
            ledger.apply_delta(e['recipient'], tuple(r - g for r, g in zip(e['receive'], e['give'])))
    ledger.reconcile(row['totals'], observer, row['own'][observer])
    if row['kind'] in ('posted', 'direct_posted'):
        m = row['market']
        ledger.offer(m['proposer'], tuple(m['give']), tuple(m['receive']), goals[m['proposer']])
    if row['kind'] == 'reply':
        m = row['market']
        ledger.reply(m['seat'], tuple(m['give']), tuple(m['receive']), m['response'], goals[m['seat']])


class Scores:
    def __init__(self):
        self.sums = defaultdict(float)
        self.counts = defaultdict(int)
        self.bins = np.zeros((10, 3))

    def add(self, name, value):
        self.sums[name] += float(value)
        self.counts[name] += 1

    def probability(self, name, p, y):
        self.add(name, (p - y) ** 2)
        if name == 'fixed_brier':
            self.bins[min(9, int(p * 10))] += (1, p, y)

    def result(self):
        result = {k: self.sums[k] / self.counts[k] for k in self.sums}
        result['counts'] = dict(self.counts)
        result['calibration_bins'] = self.bins.tolist()
        result['ece'] = sum(abs(pred - yes) for n, pred, yes in self.bins) / max(1, self.bins[:, 0].sum())
        return result


def score_game(tape, name):
    ledgers = [ForecastLedger(player_count=4, seed=tape['board'] + p,
                             **VARIANTS[name]) for p in range(4)]
    # Same empty known hands as the simulator, not unknown zero-total initialization.
    goals = None
    scores = Scores()
    for row in tape['rows']:
        if 'goals' in row:
            goals = tuple(tuple((tuple(c), w) for c, w in g) for g in row['goals'])
        for observer, ledger in enumerate(ledgers):
            start = time.perf_counter()
            apply(ledger, row, observer, goals)
            scores.add('update_ms', (time.perf_counter() - start) * 1000)
            if 'labels' not in row:
                continue
            start = time.perf_counter()
            opponents = [p for p in range(4) if p != observer]
            is_bounded = name in ('production8', 'disclosure8')
            if name == 'production8':
                samples = {p: row['bounded'][observer][str(p)] for p in opponents}
            elif is_bounded:
                samples = {p: bounded(ledger, observer, p, row['own'][observer]) for p in opponents}
            else:
                samples = None
            def predict(players, basket, samples=samples, ledger=ledger):
                if samples is None:
                    return ledger.predict(players, basket)
                # The production range sampler has no joint distribution. Its
                # natural independent-marginal union is an explicit baseline.
                failure = 1.
                for p in players:
                    hands = samples[p]
                    failure *= 1 - sum(supplies(h, basket) for h in hands) / max(1, len(hands))
                return 1 - failure
            if samples is None:
                states = np.asarray(ledger._states)
                weights = np.asarray(ledger.weights)
                funding = (states[:, opponents, None, :] >= np.asarray(BASKETS)[None, None, :, :]).all(-1)
                probabilities = (funding * weights[:, None, None]).sum(0)
                union = (funding.any(1) * weights[:, None]).sum(0)
                predictions = {(p, b): probabilities[i, j] for i, p in enumerate(opponents)
                               for j, b in enumerate(BASKETS)}
                unions = dict(zip(BASKETS, union))
            else:
                predictions = {(p, basket): predict([p], basket) for p in opponents for basket in BASKETS}
                unions = {basket: predict(opponents, basket) for basket in BASKETS}
            if name == 'joint' and 'stock_joint' in row:
                error = max(abs(predictions[p, b] - row['stock_joint'][observer][str(p)][j])
                            for p in opponents for j, b in enumerate(BASKETS))
                if error > 1e-8:
                    raise ValueError(f"stock ledger replay mismatch: {error}, version {row['version']}")
            means = {p: (tuple(sum(h[r] for h in samples[p]) / max(1, len(samples[p]))
                               for r in range(5)) if is_bounded else ledger.moments(p)) for p in opponents}
            actual = None
            if 'market' in row and row['kind'] in ('posted', 'reply', 'closed_no_partner'):
                m = row['market']
                invited = [p for p in m['audience'] if p != observer]
                if invited:
                    basket = tuple(m['receive'])
                    actual = (invited, basket, predict(invited, basket),
                              [(p, predict([p], basket)) for p in invited])
            scores.add('predict_ms', (time.perf_counter() - start) * 1000)
            # Labels are first accessed here, after every forecast has been made.
            labels = row['labels']
            for (p, basket), probability in predictions.items():
                y = supplies(labels[p], basket)
                scores.probability('fixed_brier', probability, y)
                if row['kind'] == 'DISCARD_RESOURCE' and any(e['kind'] == 'DISCARD' and e['actor'] == p
                                                            and e['resource'] is None for e in row['events'][observer]):
                    scores.probability('after_hidden_discard_brier', probability, y)
                if row['kind'] == 'closed_no_partner':
                    scores.probability('after_unsuccessful_offer_brier', probability, y)
            for basket, probability in unions.items():
                scores.probability('any_opponent_brier', probability,
                                   any(supplies(labels[p], basket) for p in opponents))
            for p, mean in means.items():
                for r in range(5):
                    scores.add('composition_mse_' + RESOURCES[r], (mean[r] - labels[p][r]) ** 2)
                scores.add('composition_mse', sum((mean[r] - labels[p][r]) ** 2 for r in range(5)) / 5)
            if actual:
                invited, basket, probability, individual = actual
                scores.probability('invited_any_brier', probability,
                                   any(supplies(labels[p], basket) for p in invited))
                for p, probability in individual:
                    scores.probability('offer_brier', probability, supplies(labels[p], basket))
    scores.add('rejuvenations', sum(ledger.rejuvenations for ledger in ledgers))
    return scores


def merge_scores(target, source):
    for k, v in source.sums.items():
        target.sums[k] += v
        target.counts[k] += source.counts[k]
    target.bins += source.bins


def paired_interval(deltas):
    values = np.asarray(deltas)
    rng = np.random.default_rng(482911)
    boot = values[rng.integers(len(values), size=(10000, len(values)))].mean(axis=1)
    return {'difference': float(values.mean()), 'bootstrap_ci95': np.quantile(boot, [.025, .975]).tolist(),
            'boards': len(values), 'board_differences': values.tolist()}


def _score_block(task):
    path, variants = task
    block = read(Path(path))
    scores = {name: Scores() for name in variants}
    for tape in block['forecast_tapes']:
        for name in variants:
            merge_scores(scores[name], score_game(tape, name))
    return block['binding']['board'], len(block['forecast_tapes']), scores


def run(panel, cache, output, variants, workers=1):
    panel, cache = Path(panel), Path(cache)
    frozen = read(panel / 'manifest.json')
    artifacts = read(panel / 'results.json')['artifacts']
    # Duplicate playing arms reuse one tape; never count them as independent games.
    keys = list(dict.fromkeys(artifacts.values()))
    sources = {str(p.name): hashlib.sha256(p.read_bytes()).hexdigest()
               for p in Path(__file__).parent.glob('hand_forecast*.py')}
    binding = {'panel': digest(frozen), 'blocks': keys, 'variants': variants,
               'sources': sources, 'baskets': BASKETS, 'bootstrap_seed': 482911}
    summary = {name: Scores() for name in variants}
    boards = defaultdict(lambda: {name: Scores() for name in variants})
    game_count = 0
    tasks = [(str(cache / (key + '.json')), variants) for key in keys]
    from contextlib import nullcontext
    with (ProcessPoolExecutor(workers, mp_context=get_context('spawn')) if workers > 1
          else nullcontext(None)) as pool:
        results = pool.map(_score_block, tasks) if pool else map(_score_block, tasks)
        for board, games, scores in results:
            game_count += games
            for name in variants:
                merge_scores(summary[name], scores[name])
                merge_scores(boards[board][name], scores[name])
            print('scored board', board, flush=True)
    board_results = {str(b): {name: s.result() for name, s in arms.items()} for b, arms in boards.items()}
    metrics = ('fixed_brier', 'any_opponent_brier', 'composition_mse', 'offer_brier', 'invited_any_brier',
               'after_hidden_discard_brier', 'after_unsuccessful_offer_brier')
    paired = {name: {metric: paired_interval([arms[name][metric] - arms['production8'][metric]
                                            for arms in board_results.values() if metric in arms[name]
                                            and metric in arms['production8']])
                     for metric in metrics if any(metric in arms[name] for arms in board_results.values())}
              for name in variants if name != 'production8'}
    report = {'binding': binding, 'games': game_count,
              'unresolved_games': sum(r['won'] is None for key in keys
                                     for r in read(cache / (key + '.json'))['rows']),
              'summary': {name: s.result() for name, s in summary.items()},
              'boards': board_results, 'paired_vs_production8': paired,
              'paired_primary_all_pairs': {
                  f'{b}_minus_{a}': paired_interval([arms[b]['fixed_brier'] - arms[a]['fixed_brier']
                                                    for arms in board_results.values()])
                  for a, b in combinations(variants, 2)}}
    Path(output).write_text(json.dumps(report, indent=2) + '\n')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--panel', required=True)
    p.add_argument('--cache', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--variants', default=','.join(VARIANTS))
    p.add_argument('--workers', type=int, default=1)
    a = p.parse_args()
    run(a.panel, a.cache, a.output, a.variants.split(','), a.workers)


if __name__ == '__main__':
    main()
