# V9 discard development panel

The experiment compares production V9's sequential discard heuristic with two policies that select the entire hand to retain. The value arm uses the production neural economic evaluator. The search arm also projects purchases for the highest-scoring hands. All three use production V9 for the rest of the game, including its multi-offer market.

The frozen [study manifest](study.json) assigns the same eight development boards and four focal seats per board to every arm. Each plays against V9, the heuristic player and greedy no-trade with a 4,000-step limit. The runner binds the source, model weights, engine, and runtime when the study starts. Seed `917406` fixes Python hashing.

Before gameplay, we specified paired focal wins against V9 as the primary outcome, with search versus value as a secondary comparison. Count an assignment as unresolved if either game fails to finish. Report gained and lost wins, and estimate uncertainty from the eight board-level differences in win rates (two-sided approximate 95% Student t intervals, seven degrees of freedom, unadjusted). Report mean decision latency weighted by the number of focal decisions. This development panel can nominate a candidate for a separate, fresh confirmation study. Both policies remain experimental.

From the repository root, using the project environment, run

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m colonist_rl.v9_research \
  --manifest docs/experiments/v9-discards/study.json \
  --output runs/v9-discards-development --cache runs/research-cache --workers 4
```
