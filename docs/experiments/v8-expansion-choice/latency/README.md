# Decision latency on recorded purchase menus

On these recorded positions, the median paired time added by the site forecast was **0.773 ms**, and the card-first rule added **0.012 ms**. The table reports elapsed time for a single call to the player's action method. The paired difference subtracts stock time from challenger time on the same view and repetition. Its percentiles can differ from the differences between the two arms' percentiles. [Timing samples](samples.json.gz) · [Summary](summary.json)

| Purchase menus | Views | Calls per arm | Stock median / p95 | Challenger median / p95 | Paired added median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| STAC settlement plus a second settlement or city | 24 | 384 | 10.70 / 60.34 ms | 11.86 / 56.06 ms | +0.773 / +9.80 ms |
| First eligible settlement versus development card | 20 | 320 | 6.74 / 21.68 ms | 6.70 / 30.33 ms | +0.012 / +4.75 ms |

The site workload includes all seven development and 17 holdout labeled STAC menus in the exact-site agreement audit. The card workload includes the first eligible root on each of the 20 enrolled boards from the 48-board decision-fork study. Both players received the same recorded player observation and fresh planner memory. The site candidate changed seven choices and the card candidate changed 20. Each pair selected the same legal action consistently across repetitions. [STAC workload](../site-agreement.json) · [Natural card roots](../card-forks/boards.jsonl.gz)

Each arm first acted once outside the timer on each view to warm shared process caches. Timing covered 16 paired repetitions per view, alternating which arm acted first. Construction, data loading, observation decoding, trade proposals and simulator steps were outside the timer. The process ran on a shared host alongside other work. Tail timings include scheduling noise. These purchase menus give targeted decision costs. Full-game latency with lived-in planner memory and a production serving budget require a different workload.

To check the stored results or repeat the timing from the repository root, run the following commands. Measuring again replaces the local samples.

```sh
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
script=docs/experiments/v8-expansion-choice/latency/measure.py
.venv/bin/python "$script" score
.venv/bin/python "$script" measure
```
