(evaluation-and-training)=
# How we test and train a bot

A good comparison asks one question about a change in play. For example, does letting the bot try another trade price help it win more games? The [experiment guide](experiments.md) shows what we have tried.

## Compare two policies

A **policy** is the bot's rule or model for choosing an action. To compare two policies, put each one in the same seat on the same board, against the same three rivals. Start from matching chance inputs, such as dice seeds. This gives two games for each board and seat. Trade and build decisions can still send the games down different paths.

Suppose the new trader wins where the old trader loses in two paired games. The opposite happens in one pair, and the two outcomes match in the fourth. The new trader gained one win across four pairs, a difference of 25 **percentage points**. Four pairs are enough to illustrate the calculation. A strength test needs many more boards.

1. Freeze both policies, their learned weights, the opponents, the rules, the chance inputs, the step limit, and the success criteria.
2. Use development boards to choose a candidate. Compare the frozen candidate and baseline on separate confirmation boards and rotate through all four seats.
3. Record wins gained and lost on matched seats, games that reached the step limit without a winner, and time spent making decisions.
4. Estimate uncertainty by resampling complete boards. The four seats share the same layout, so their outcomes can be related. A win difference with an interval spanning zero leaves the direction of the effect uncertain.

The {ref}`V10 price-ladder study <v10-release>` is a full example. The [external benchmark](sota.md) also explains what changes when four different bots sit at the same table.

## How policies learn

- **Imitation** teaches a model to reproduce another player's choices. A model can learn to rank settlement sites that a slower search prefers. [V11 setup model](v11.md)
- **Value prediction** teaches a model to estimate the promise of a position, such as the chance of each seat winning. A search can use the estimate to compare branches before a simulated game ends. [V12 search](v12.md)
- **Reinforcement learning** trains a policy from the outcomes of its actions. In **self-play**, copies of the bot generate games for training. [What we learned from self-play](reinforcement-learning.md)
- **Compression** makes a model smaller by approximating its weights or learning a smaller model. Compare the moves it chooses, decision time, and full-game results. [Compact256](v12.md)

{repo}`Learning protocol <docs/learning-protocol.md>` · {repo}`Historical training notes <docs/training-history-through-checkpoint08.md>`

## From manifest to result

A **manifest** records the inputs for a comparison, including the policies, board seeds, and rules. Use the shared runner for new V9 production-market studies. Keep a shared results cache so a compatible study can reuse completed board blocks. The historical neural checkpoint evaluator used separate single-offer rules. Read its results under those original rules.

The {repo}`example manifest <examples/neural-policy/manifest.json>` selects the [experimental neural player](neural.md) for a smoke test. For a strength test, prepare a separate manifest with your frozen policies and boards. Save it as `runs/my-study.json`, then run from the repository root.

```sh
PYTHONHASHSEED=917406 uv run python -m colonist_rl.v9_research \
  --manifest runs/my-study.json --output runs/my-study \
  --cache runs/research-cache --workers 4
```

Read the paired outcomes and timings in the output directory. Save that directory with the manifest and keep the cache for compatible future runs.

{repo}`Runner protocol and cache guide <docs/v9-research.md>` · {repo}`Manifest validation <src/colonist_rl/v9_research.py::validate>` · {repo}`Board runner <src/colonist_rl/v9_research.py::run>` · {repo}`Result summarizer <src/colonist_rl/v9_research.py::summarize>` · {repo}`Runner tests <tests/test_v9_research.py>`
