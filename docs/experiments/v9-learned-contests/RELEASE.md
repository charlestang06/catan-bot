# Release integration replay

Replay the original 16 confirmation boards and four seats per arm once through the released multi-offer harness. Pin stock and the two bot opponents to `v9-direct-price`, the classic strategy underlying the historical `v9` alias. The human proxy, learned checkpoint, fixed comparator, seat order, step limit and hash seed follow the original confirmation. Freeze all package sources and weights before the replay. This is a compatibility check on the existing confirmation boards. The independent training and development partitions keep their original assignments.

Verify every board/seat/arm against the original cached game. Compare winners, focal points, turn and location of every focal settlement, and recorded overrides. A replay passes exact gameplay parity when all 192 games finish and every checked gameplay field matches. Report any differences, completed counts, paired wins with whole-board uncertainty, and decision latency. The learned selector is opt-in.

## Results

All 192 games resolved and matched the original records on every checked field, including winners, focal scores, settlement vertices and turns, overrides, step counts, action counts and trading totals. Classic and learned V9 each won 19 of the same 64 games. The learned selector built 33 contested settlements, compared with 31 for classic. The hand-written rule won 18 games and built 31 contested settlements. Refitting from the STAC export reproduced the checkpoint byte for byte and reproduced the training and validation statistics. [Verification results](release-results.json) · [Game receipts](release-replay.zip)

The paired learned-minus-classic win difference was 0 percentage points with no switched wins. Resampling the same 16 boards gives [0, 0] for this panel. The original report gives the uncertainty for new boards. The fixed rule lost one paired win, a difference of −1.56 percentage points with a descriptive 95% whole-board interval of [−4.69, 0.00]. Decision-weighted mean latency and median per-game p95 were 16.5 / 69.0 ms for classic, 25.4 / 96.4 ms for learned, and 20.4 / 82.4 ms for fixed. Timings exclude proposal time and depend on concurrent machine load.

From the repository root, replay with the shared runner and the release manifest.

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python -m colonist_rl.v9_research \
  --manifest docs/experiments/v9-learned-contests/release-replay.json \
  --output runs/learned-contest-release --cache runs/research-cache --workers 6
```

The original and release archives each include a manifest, result index and 48 four-seat blocks with SHA-256 digests. Extract either into its own directory and use the study's `analyze.py PANEL CACHE OUTPUT` to verify the digests and regenerate the paired statistics.
