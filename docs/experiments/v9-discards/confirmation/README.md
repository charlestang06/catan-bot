# V9 value discard confirmation

The development panel selected whole-hand value for its latency and paired outcomes. This panel compares the selected default, `v9`, with the previous production policy, now named `v9-discard-heuristic`. The opponent lineup uses that explicit previous policy so the matchup stays the same as in development.

The [frozen study](study.json) assigns both policies all four seats on each of 24 fresh boards. All 192 games use the production multi-offer market and a 4,000-step limit. The harness freezes the source digest, model weights and runtime before the first game. Python hashing uses seed 917406. There is one final analysis.

The primary outcome is the difference in focal win rates on matched board and seat assignments. We count wins gained and lost and compute an approximate two-sided 95% Student t interval over the 24 within-board differences (23 degrees of freedom). Evidence for a win-rate improvement requires every game to finish and the interval's lower bound to exceed zero. Report unresolved games and action-weighted mean latency for focal decisions and for discard actions. The release sets the requested default even if the win-rate estimate is inconclusive.

All 192 games finished. Whole-hand value won 54/96 and the previous policy won 51/96. Value gained four matched wins and lost one, a difference of +3.1 percentage points. The approximate 95% interval spans −1.6 to +7.9 points, leaving the win-rate improvement inconclusive. [Paired results](results.json) · [Board differences and timing](summary.json)

| Policy | Mean ms per atomic discard | Discard actions | Mean ms per focal decision |
| --- | ---: | ---: | ---: |
| New default, whole-hand value | 0.47 | 344 | 22.33 |
| Previous default, sequential heuristic | 3.98 | 347 | 32.84 |

Discard timing includes the first prompt that selects the target hand and each subsequent prompt that follows it. The workload and concurrency affect wall-clock timing. The two focal policies made 1,371 and 1,337 multi-recipient offers, respectively.

The package sources and weights in commit `87bf0944` match the [frozen runtime manifest](manifest.json). For exact reproduction, check out the report commit `377592ef`, which contains those sources and the cache. On the recorded runtime, unpack the [48 cache blocks](cache.tar.gz) from this report into a cache directory and run the shared harness. To replay the games, use an empty cache.

```sh
study=docs/experiments/v9-discards/confirmation
mkdir -p runs/discard-confirm-cache
tar -xzf "$study/cache.tar.gz" -C runs/discard-confirm-cache
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m colonist_rl.v9_research --manifest "$study/study.json" \
  --output runs/discard-confirm-replay --cache runs/discard-confirm-cache --workers 6
```

After integrating the settlement contest presets from PR #29, we replayed the first two confirmation boards in all four seats with each discard policy at `c8903926`. All 16 games finished and matched every original non-timing field, including winners, points, step counts, focal action counts and market activity. [Integration smoke manifest](integration-smoke.json)
