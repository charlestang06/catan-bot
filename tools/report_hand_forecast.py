"""Render the frozen opponent-hand forecast benchmark as a Markdown report."""
import json
from pathlib import Path

ROOT = Path('docs/experiments/opponent-hand-forecast')


def render():
    x = json.loads((ROOT / 'confirmation-results.json').read_text())
    dev = json.loads((ROOT / 'development-results.json').read_text())
    names = list(x['summary'])
    boards = list(x['boards'].values())
    mean = lambda name, metric: sum(b[name][metric] for b in boards if metric in b[name]) / sum(metric in b[name] for b in boards)
    def delta(a, b, metric='fixed_brier'):
        if metric == 'fixed_brier':
            key = b + '_minus_' + a
            if key in x['paired_primary_all_pairs']:
                return x['paired_primary_all_pairs'][key]
            v = x['paired_primary_all_pairs'][a + '_minus_' + b]
            return {'difference': -v['difference'], 'bootstrap_ci95': [-v['bootstrap_ci95'][1], -v['bootstrap_ci95'][0]]}
        return x['paired_vs_production8'][b][metric]
    def ci(v):
        return f"{v['difference']:+.6f} [{v['bootstrap_ci95'][0]:+.6f}, {v['bootstrap_ci95'][1]:+.6f}]"
    base, final = mean('production8', 'fixed_brier'), mean('all', 'fixed_brier')
    main = delta('production8', 'all')
    lines = ['# Opponent hand forecasts: frozen confirmation', '',
             f"The preselected combined tracker reduced named-opponent fixed-basket Brier score from **{base:.6f} to {final:.6f}** "
             f"(**{100*(1-final/base):.1f}% lower**). The paired board change was **{ci(main)}**. "
             + ('Lower is better. The result meets the predeclared accuracy criterion.' if main['bootstrap_ci95'][1] < 0 else 'The result does not meet the predeclared accuracy criterion.'), '',
             (f"Confirmation used **{len(boards)} unseen boards, {x['games']} seat games, {x['unresolved_games']} unresolved games**. "
             f"Development used three disjoint boards and {dev['games']} seat games. The finalist and all diagnostic arms were frozen in "
             '[SELECTION.json](SELECTION.json) before confirmation collection/scoring. No holdout-driven reselection occurred.'), '',
             '## Which evidence helped on unseen boards', '',
             ('Scores below give every board equal weight. Intervals resample whole boards, preserving all seats, events, opponents and probes together '
             '(10,000 paired bootstrap draws, seed 482911). The finalist-versus-production comparison is the single confirmatory test. '
             'Component intervals are predeclared diagnostics, unadjusted for multiple comparisons.'), '',
             '| Tracker | Fixed-basket Brier | Change versus production [95% CI] |',
             '|---|---:|---:|']
    for name in names:
        lines.append(f"| {name} | {mean(name,'fixed_brier'):.6f} | {'—' if name == 'production8' else ci(delta('production8', name))} |")
    lines += ['', '| Isolated addition | Paired Brier change [95% CI] |', '|---|---:|']
    for label, a, b in [
        ('Use existing weighted joint posterior', 'production8', 'joint'),
        ('Persist disclosures, keep bounded sampler', 'production8', 'disclosure8'),
        ('Persist disclosures on joint posterior', 'joint', 'disclosure_joint'),
        ('Strategic discards on joint posterior', 'joint', 'strategic_joint'),
        ('Soft offers/replies and willingness on joint posterior', 'joint', 'behavior_joint'),
        ('Add strategic discards to disclosure + behavior', 'disclosure_behavior', 'all'),
        ('Add behavior to disclosure + strategic discards', 'disclosure_strategic', 'all')]:
        lines.append(f'| {label} | {ci(delta(a,b))} |')
    lines += ['', ('A negative point estimate with an interval crossing zero is suggestive, not a resolved component gain. '
              'The frozen finalist is the development-selected combined tracker; confirmation does not reselect among arms or establish an optimum over all possible trackers.'), '',
              '## Secondary forecasts and event slices', '',
              '| Metric | Production | Finalist | Paired change [95% CI] |', '|---|---:|---:|---:|']
    for metric in ['composition_mse','any_opponent_brier','offer_brier','invited_any_brier',
                   'after_hidden_discard_brier','after_unsuccessful_offer_brier']:
        lines.append(f"| {metric} | {mean('production8',metric):.6f} | {mean('all',metric):.6f} | {ci(delta('production8','all',metric))} |")
    lines += ['', ('Composition is mean squared error in card counts. Fixed-probe union asks whether any of the three opponents can supply the basket. '
              'Offer metrics use the actual requested basket and invited opponents (excluding the observer). '
              'Hidden-discard rows score the discarding opponent immediately after each concealed card removal; unsuccessful-offer rows score all opponents '
              'at no-partner closure, after the explicit replies have arrived.'), '',
              '| Resource composition MSE | Production | Finalist |', '|---|---:|---:|']
    for r in ['WOOD','BRICK','SHEEP','WHEAT','ORE']:
        metric = 'composition_mse_' + r
        lines.append(f"| {r} | {mean('production8',metric):.6f} | {mean('all',metric):.6f} |")
    lines += ['', '## Calibration and latency', '',
              (f"Pooled ten-bin ECE: production **{x['summary']['production8']['ece']:.6f}**, finalist **{x['summary']['all']['ece']:.6f}**. "
              'Calibration rows contain the bin count, average predicted supply probability and observed supply frequency; bins differ in membership by tracker.'), '',
              '| Probability bin | Production n / prediction / frequency | Finalist n / prediction / frequency |', '|---|---:|---:|']
    for i,(a,b) in enumerate(zip(x['summary']['production8']['calibration_bins'], x['summary']['all']['calibration_bins'])):
        def fmt(v):
            n,p,y=v
            return f'{int(n)} / {p/n:.4f} / {y/n:.4f}' if n else '0 / — / —'
        lines.append(f'| {i/10:.1f}–{(i+1)/10:.1f} | {fmt(a)} | {fmt(b)} |')
    lines += ['', '| Replay latency, mean milliseconds | Production | Finalist |', '|---|---:|---:|']
    for metric in ['update_ms','predict_ms']:
        lines.append(f"| {metric} | {x['summary']['production8'][metric]:.4f} | {x['summary']['all'][metric]:.4f} |")
    lines += ['', ('These are wall-clock replay measurements with four board workers, excluding gameplay, tape collection, label scoring and public-context construction. '
              'Production prediction timing uses saved bounded hands and therefore excludes their original generation cost. '
              'Prediction timing covers all 25 fixed baskets for all opponents, their union, resource means and any applicable offer probes; '
              'update timing is per observer event, prediction timing per sampled observer frame. '
              'Shared utility caches and fixed variant order make these descriptive latency estimates, not a controlled production speed comparison.'), '',
              '## Audit and limits', '',
              (f"The confirmation primary metric contains {x['summary']['all']['counts']['fixed_brier']:,} named-opponent/probe forecasts. "
              f"Mean particle rejuvenations per game (sum across four observers): production {x['summary']['production8']['rejuvenations']:.3f}, "
              f"finalist {x['summary']['all']['rejuvenations']:.3f}. Rejuvenation preserves conservative public bounds but can lose posterior detail."), '',
              ('All joint-baseline forecasts match the stock observer ledger within 1e-8 at every recorded fixed probe. '
              'Replay takes public deltas, per-observer steal/discard redactions, public totals, and only that observer’s own hand. '
              'Stock policies alone choose gameplay. Changing all evaluation labels in the information-isolation test leaves subsequent predictions unchanged. '
              'Unanswered invitees stay separate from explicit refusals; neither silence nor a soft refusal becomes a hard absence constraint.'), '',
              ('The study uses stock-V9 synthetic public-market histories, with market posts/replies treated as public. '
              'Strategic discards use the public heuristic recipe utility and a 20% random-card fallback; behavior is an approximate utility/willingness model. '
              'Results do not establish accuracy against humans or other policies, late-game populations absent from these histories, or improved playing strength. '
              'Only one particle seed per board/observer was used. Whole-board intervals capture board variation, not an additional independent particle-seed variance experiment. '
              'Offer-triggered frames are common in this event-weighted protocol, so the primary metric should not be interpreted as a uniformly sampled wall-clock game state.'), '',
              '## Reproduction', '',
              ('Run the development commands in [PROTOCOL.md](PROTOCOL.md), then the confirmation commands below. '
              'Use a new output directory if source identity changes. The runner’s frozen manifests and shared cache digests bind exact production sources, engine and policies. '
              'Experimental source snapshots are in `development-source/` and `confirmation-source/`; current source implements the same forecasts with parallel scoring support. Unrelated ongoing work changed `e2e_competition.py` after history collection completed; the forecaster/scoring freeze remained intact. Consequently, rerunning the production collector from the current working tree requires a new output directory and creates a new conservative package identity. The saved, digest-checked tapes remain the exact scoring inputs for this report.'), '',
              '```sh',
              'mkdir -p runs/hand-forecast-cache',
              'tar -xzf docs/experiments/opponent-hand-forecast/replay-cache.tar.gz -C runs/hand-forecast-cache',
              'PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \\\n .venv/bin/python -m colonist_rl.v9_research \\\n --manifest docs/experiments/opponent-hand-forecast/confirmation.json \\\n --output docs/experiments/opponent-hand-forecast/confirmation-regenerated-panel \\\n --cache runs/hand-forecast-cache --workers 4',
              'OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python \\\n -m colonist_rl.hand_forecast_benchmark \\\n --panel docs/experiments/opponent-hand-forecast/confirmation-panel \\\n --cache runs/hand-forecast-cache \\\n --output docs/experiments/opponent-hand-forecast/confirmation-recomputed-results.json --workers 4',
              '.venv/bin/python tools/report_hand_forecast.py', '```', '',
              ('The collector command regenerates histories into a new panel under the current source identity. The scoring command deliberately replays the original saved tapes into a new result file; the report command renders the saved published results. Machine-readable results include pooled metrics, calibration counts, every board score and all pairwise primary differences. '
              'No V10 files or playing policy were changed by this study.')]
    (ROOT/'REPORT.md').write_text('\n'.join(lines)+'\n')


if __name__ == '__main__':
    render()
