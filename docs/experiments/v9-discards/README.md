# V9 discard development panel

This study evaluated both variants before whole-hand value became the default. Its `v9` baseline is the player now named `v9-discard-heuristic`. The [confirmation study](confirmation/README.md) tests the new default on fresh boards.

The experiment compares production V9's sequential discard heuristic with two policies that select the entire hand to retain. Both experimental policies enumerate the retained hands allowed by the remaining discard count and apply the production neural economic evaluator. They keep their chosen target across the simulator's one-card prompts. All three arms use the production V9 multi-offer market.

The value arm takes the highest-scoring hand. The search arm keeps up to eight finalists. On its own turn, it reserves a place for a hand that directly funds a one-build win, if available. On other turns it projects production through its own next roll in 36 shared dice scenarios. For each finalist it evaluates holding the cards or buying one legal road, settlement, city or development card, including available port and bank exchanges. When V9 can build this turn, a certain win takes priority over a trade that depends on unknown bank stock. The policy uses public resource totals and cards returned by its discard to bound the available bank stock. It then ranks finalists by how often they can win at the next purchase opportunity and by mean economic value. The forecast samples robber locations uniformly and omits theft, player trades, intervening rival builds and development card faces.

The frozen [study manifest](study.json) assigns the same eight development boards and four focal seats per board to every arm. Each plays against V9, the heuristic player and greedy no-trade with a 4,000-step limit. The runner binds the source, model weights, engine, and runtime when the study starts. Seed `917406` fixes Python hashing.

Before gameplay, we specified paired focal wins against V9 as the primary outcome, with search versus value as a secondary comparison. Count an assignment as unresolved if either game fails to finish. Report gained and lost wins, and estimate uncertainty from the eight board-level differences in win rates (two-sided approximate 95% Student t intervals, seven degrees of freedom, unadjusted). Report mean decision latency weighted by the number of focal decisions. This development panel can nominate a candidate for a separate, fresh confirmation study. Both policies were experimental during this study.

In the first development run (source commit `b60b95b3`), each challenger won 21 games and current V9 won 17. A separate tactical check then found that the search arm could give up a funded settlement win for a city requiring uncertain bank ore. We corrected that priority and repeated the full panel on the same development boards. The results below describe the corrected source (commit `8fafff9e`). Both runs had identical winners, step counts, and per-game action counts. They cover the same eight independent boards.

## Results

All 96 games finished. Both challengers gained four wins over V9 and lost none on the 32 matched seats. The focal win outcome differed twice between the two challengers, with one win unique to each. The eight-board intervals include zero in all three comparisons.

| Focal policy | Wins / games | Wins gained / lost vs V9 | Paired win-rate difference (approx. 95% interval) | Mean ms per atomic discard | Mean ms per focal decision |
| --- | ---: | ---: | ---: | ---: | ---: |
| V9 | 17 / 32 | — | — | 2.76 | 25.22 |
| Whole-hand value | 21 / 32 | 4 / 0 | +12.5 pp (−3.3 to +28.3) | 0.14 | 22.89 |
| Value + finalist search | 21 / 32 | 4 / 0 | +12.5 pp (−6.9 to +31.9) | 1.40 | 26.03 |

Search minus value was 0.0 percentage points (−11.2 to +11.2). The focal seat discarded in 19 of 32 assignments for each policy. In the other 13 assignments, all three had identical winners, point totals, step counts and focal action counts. The timing means cover 126, 119 and 100 individual discard actions respectively, including the cached prompts after a target was chosen. Latencies are wall-clock observations from a six-worker run and vary with the positions reached. Across all 32 games, the focal policies made 489, 483 and 478 multi-recipient offers respectively.

| Board | V9 wins / 4 | Value wins / 4 | Search wins / 4 |
| --- | ---: | ---: | ---: |
| 729105700 | 3 | 3 | 3 |
| 729105701 | 2 | 2 | 2 |
| 729105702 | 2 | 2 | 2 |
| 729105703 | 1 | 2 | 3 |
| 729105704 | 1 | 2 | 1 |
| 729105705 | 4 | 4 | 4 |
| 729105706 | 1 | 3 | 3 |
| 729105707 | 3 | 3 | 3 |

The value arm is the cheaper candidate for confirmation on fresh boards. These development results leave its win-rate advantage uncertain.

## Reproduction

This is the development study of the pre-promotion players. For exact reproduction, check out `939f5cf9` before running the following command. At that revision `v9` names the heuristic discard incumbent. See the [fresh-board confirmation](confirmation/README.md) for the promoted default.

The runner produced the [frozen source and runtime manifest](records/manifest.json), [paired results](records/results.json), and [per-game cache blocks](records/cache/). All 24 archived blocks passed a second harness run on the recorded runtime. To reproduce that cache check, use `--cache docs/experiments/v9-discards/records/cache` in the command below.

From the repository root, using the project environment, run

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m colonist_rl.v9_research \
  --manifest docs/experiments/v9-discards/study.json \
  --output runs/v9-discards-development-bank-fix --cache runs/research-cache --workers 6
```
