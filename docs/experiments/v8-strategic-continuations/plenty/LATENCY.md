# Decision cost of the Year of Plenty finish search

The eligibility check added less than one microsecond at the median on ordinary menus. When a card was playable, the cost ranged from **0.50 to 457.79 ms** across four historical human decisions. The archived nine-point winning decision took **336.60 ms wall time and 72.02 ms CPU time** at the median. These are incremental costs after stock v8 has chosen its action. [Per-menu measurements](latency.json)

The STAC archive supplied 1,597 ordinary, rolled, own-turn menus across 12 games. Of these, 218 had seven to nine known points. Four menus, all at seven points and spread across two games, contained a playable Year of Plenty. Thus the full search was eligible in **4/1,597 ordinary menus (0.25%)**, or **4/218 late menus (1.83%)**. All four had 15 legal resource choices and returned no proof. The separate simulator decision was selected because it had a known proof and is excluded from those coverage figures. [Historical source](../../../../datasets/stac-decisions-v1/README.md) · [Measured positions](latency.json)

| Recorded menu | Menus timed | Additional wall time, median | Additional CPU time, median |
| --- | ---: | ---: | ---: |
| Outside the 7–9 score range | 32 of 1,379 | 0.55 µs | 0.55 µs |
| At 7–9 points without a legal card action | 32 of 214 | 0.82 µs | 0.82 µs |
| League 5, game 4, decision 248 | 1 | 0.50 ms | 0.50 ms |
| League 1, game 1, decision 276 | 1 | 4.96 ms | 4.06 ms |
| League 1, game 1, decision 295 | 1 | 69.68 ms | 15.63 ms |
| League 5, game 4, decision 282 | 1 | 457.79 ms | 98.47 ms |
| Archived board `999342111`, decision 349, four-action win | 1 | 336.60 ms | 72.02 ms |

The two rejection groups had 95th-percentile per-menu median overheads of 1.00 µs and 1.57 µs. Across the four eligible STAC menus, the median of their individual medians was 37.32 ms wall time and 9.85 ms CPU time. There are only four historical eligible menus, so their individual measurements show the range better than an aggregate percentile.

One process with one compute thread ran the benchmark on an eight-logical-CPU arm64 Mac. Concurrent simulations were active. The one-minute system load average was 334 before timing and 323 after. On the archived winning menu, the elapsed time was 4.7 times its CPU time. These wall times describe a heavily contended machine. The benchmark does not establish an unloaded or service-level latency target.

Each historical view used an ordinary v8 action chosen from its exact legal menu. The simulator root preserved the policy state from its original trajectory. With that stock decision already available, the benchmark compared the frozen rule's eligibility, existing win guards and bounded proof search with returning that same stock decision. It reset the per-call bookkeeping outside the timer, warmed each view once, then alternated measurement order for 11 paired rounds. Each rejection timing batched 256 calls. Eligible measurements used one call per round. The timings cover selection of the first action and exclude subsequent execution of its certified route. [Benchmark](latency.py)

Run the benchmark from the repository root.

```sh
env PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 NUMEXPR_NUM_THREADS=1 .venv/bin/python docs/experiments/v8-strategic-continuations/plenty/latency.py
```
