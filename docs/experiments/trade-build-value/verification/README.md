# Independent gameplay verification

The verifier reads compressed case rows directly, checks their frozen board and source identities, and recomputes the published panel statistics. It uses its own implementation of the paired contrasts, complete-board resampling, assigned-pool and seat comparisons, offer and conversion counts, latency quantiles and proper scoring rules. It checks both discordant win counts and the full joint win table. A named comparison includes only boards where both policies played all four seats. The single excluded smoke board has no bootstrap interval.

Each row must identify the expected layout, seat, clockwise lineup and chance stream. The verifier regenerates all 558 layout hashes from the rule engine, compares against the previous study's boards and validates every case-lock receipt. For each pair of guarded rankers it identifies the first differing actual proposal independently by walking the two lists. Each first difference must contain two extra proposals from an identical public prefix. In games where they never differ, the entire terminal action-history digest and winner must match. All archived changed observations are deserialized, and both eligible menus, rankings, forecast probabilities, class values and chosen terms are recomputed.

The complete reruns were specified before the panels finished:

| Panel | Board and zero-based focal seat | Opponents |
| --- | --- | --- |
| Pilot | 198965000, seat 2 | Three v5 planners |
| Confirmation | 198966000, seat 0 | Three v5 planners |
| Confirmation | 198966001, seat 3 | One v5 planner and two specialists |

Each policy plays its own physical game through termination from the original board and chance seed. These reruns use one real focal policy instance for proposals and ordinary moves. All non-timing arm fields, all common-turn dice, complete setup, offer outcomes, terminal traces and the first different public state are checked. The reference v5 and learned trajectories are additionally reproduced using the earlier, unforked trade-study runner. Trials and the verifier share the corrected engine and policies. Action-history digests allow the published case archive to omit full step-by-step logs.

From a clean checkout, use the [frozen v5 environment](../../trade-scorer-replay/REPRODUCE.md). After extracting the working policy archive, run from the repository root:

```sh
export PYTHONPATH="$PWD/runs/second-tournament-replay/policy/src"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/trade-build-value/verification/verify.py --panel all
```

Each panel writes a deterministic receipt alongside this file. The receipts contain source and artifact hashes, fully paired outcomes by arm, seat and pool, the number of saved menus independently re-scored, and non-timing trajectory hashes for the fixed reruns. The `--skip-replays` option verifies published cases without writing receipts.

The confirmation receipt also recomputes the five win totals on the first 128 boards alone, along with the three whole-board intervals comparing each build forecast to the learned trade policy on those same assignments. This lets readers compare the history, terms-only and prior forecasts on an identical set of 512 seats.

For every fallback offer, including refusals, the verifier regenerates the terms-only and prior probabilities from the actual logged resource transfer. It checks that the history model used its prescribed terms-only fallback whenever the public prefix was unavailable. The `fixed_forecast_offer_rows` count includes each policy's offers on shared trajectories.
