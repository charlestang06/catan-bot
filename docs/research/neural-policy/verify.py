"""Recount archived four-seat results and compute the exact empirical board bootstrap."""
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path


def percentile(distribution, p, denominator):
    """Linearly interpolate the sorted bootstrap samples, represented by counts."""
    total = sum(distribution.values())
    h = Fraction(p) * (total - 1)
    lower, remainder = divmod(h.numerator, h.denominator)
    upper = lower + bool(remainder)
    found = {}
    cumulative = 0
    for value, frequency in sorted(distribution.items()):
        cumulative += frequency
        for rank in (lower, upper):
            if rank not in found and rank < cumulative:
                found[rank] = value
        if upper in found:
            break
    return float((found[lower] + Fraction(remainder, h.denominator) * (found[upper] - found[lower])) / denominator)


def interval(nets):
    """Resample N complete boards with replacement; the within-board seats stay together."""
    board_counts = Counter(nets)
    distribution = {0: 1}
    for _ in nets:
        following = Counter()
        for current, ways in distribution.items():
            for net, multiplicity in board_counts.items():
                following[current + net] += ways * multiplicity
        distribution = following
    return [percentile(distribution, p, 4 * len(nets)) for p in ('0.025', '0.975')]


def main():
    path = Path(__file__).with_name('paired-wins.json')
    buf = path.read_bytes()
    print('Evidence SHA-256', hashlib.sha256(buf).hexdigest())
    archive = json.loads(buf)
    if archive['format'] != 'paired-focal-win-evidence-v1':
        raise ValueError('Unknown evidence format')
    for name, data in archive['cohorts'].items():
        boards = data['boards']
        assert len(set(boards)) == len(boards)
        masks = data.get('seat_win_masks')
        if masks:
            for arm_rows in masks.values():
                assert len(arm_rows) == len(boards)
                assert all(type(x) is int and 0 <= x < 16 for x in arm_rows)
        for comparison in data['comparisons']:
            a, b = comparison['arms']
            wins = comparison['wins']
            if masks:
                sa = [x.bit_count() for x in masks[a]]
                sb = [x.bit_count() for x in masks[b]]
                assert [sum(sa), sum(sb)] == wins
                nets = [x-y for x,y in zip(sa,sb,strict=True)]
            else:
                nets = data['net_focal_wins_by_board']
            assert len(nets) == len(boards) and all(-4 <= x <= 4 for x in nets)
            assert sum(nets) == wins[0] - wins[1]
            delta = sum(nets) / (4 * len(nets))
            exact = interval(nets)
            reported = comparison['reported_paired_95']
            # Some original studies used 20,000 seeded bootstrap draws. A
            # finite-sample percentile can land in an adjacent discrete bin.
            discrepancy = max(abs(x-y) for x,y in zip(exact,reported,strict=True))
            assert discrepancy <= 1 / (4 * len(nets)) + 1e-12, (name, exact, reported)
            print(f'{name:27} {a} / {b}: {wins[0]} / {wins[1]} in {4*len(boards)}; '
                  f'{100*delta:+.2f} pp, exact [{100*exact[0]:+.2f}, {100*exact[1]:+.2f}], '
                  f'archived [{100*reported[0]:+.2f}, {100*reported[1]:+.2f}]')


if __name__ == '__main__':
    main()
