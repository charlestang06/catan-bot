# Hand forecast inference latency

On 12 held-out stock V9 game histories, the combined tracker took 0.564 ms per sampled observer frame for the whole forecast workload. The production eight-hand sampler took 0.751 ms. The mean paired difference across boards was −0.187 ms (95% board-bootstrap interval −0.251 to −0.134 ms). Both timings include initialization, all intervening evidence updates, a public belief summary, and query-time preparation. The batch computes resource means, funding probabilities for all three opponents across 25 baskets, and the probability that at least one opponent can supply each basket.

| Operation | Production mean | Combined mean | Production p95 | Combined p95 |
|---|---:|---:|---:|---:|
| Public event update | 0.2052 ms | 0.2056 ms | 0.3822 ms | 0.3866 ms |
| One opponent and basket | 0.0523 ms | 0.0169 ms | 0.0752 ms | 0.0274 ms |
| Three opponents and 25 baskets | 0.2812 ms | 0.1229 ms | 0.3562 ms | 0.1839 ms |

These are measurements of the forecasting component on this machine. Updating the ledger alone had a paired difference of +0.0005 ms (95% interval −0.0185 to +0.0190 ms). The full V9 and V10 decision paths also spend time evaluating and pricing quotes. If a playing adapter maintains a second ledger alongside the original, both update costs apply.

The serial replay sampled one complete game per confirmation board, cycling through all four focal seats, and used all four observer streams. Each tracker ran twice on every game in opposite order, with shared caches cleared before each arm. This produced 14,996 distinct sampled observer frames, each measured twice. Both query paths built their hand representations and computed the same output quantities using NumPy for the batch. Regenerated stock samples had to match the archived production samples at every sampled frame. Query times in the table are pooled across frames. The amortized figures and confidence intervals above give each board equal weight. Running the public game, decoding native observations, constructing public heuristic goals, and running a neural network are outside the timed calls.

Run from the repository root after restoring the confirmation cache.

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python tools/time_hand_forecasts.py
```

The per-board timings, intervals, and source digest are in [latency.json](latency.json).
