# Evaluation and training

## Compare two policies

1. **Freeze the experiment.** Pick the two policies, opponent lineup, boards, step limit, and success criteria. Freeze sources and learned weights.
2. **Pair the games.** Play the baseline and challenger in the same seat with the same board, rivals, and chance assignments. Rotate the focal player through the seats.
3. **Measure the difference.** Count the games won only by the challenger and only by the baseline. The net gain divided by the number of pairs gives the change in win rate.
4. **Check uncertainty and cost.** Resample whole boards for an interval, since seats on the same board are related. Report unresolved games and decision latency.
5. **Confirm on fresh boards.** Use development games to select changes. Keep confirmation boards separate and reuse the frozen experiment settings.

For example, the V10 release gained 158 wins and lost 77 on 768 matched assignments. That is 81 additional wins, or about 10.55 percentage points.

{repo}`Shared production research runner <docs/v9-research.md>` · {repo}`V10 qualification <docs/experiments/v10-strength/QUALIFICATION.md>`

## How policies learn

- **Imitation.** Learn to reproduce choices made by a teacher. V11 uses this approach for its compact settlement model.
- **Value prediction.** Learn to score a position or a possible result. A purchase can be scored by comparing the position before and after spending.
- **Self-play.** Generate games with policies playing against each other. The project tested both a recurrent reinforcement-learning learner and separate end-to-end graph policies.
- **Compression.** Fit or store a smaller model that approximates a larger one. Measure agreement, latency, and full-game results independently.

The historical neural checkpoint evaluator allowed one offer at a time under its own rules. Use the production-market runner for new V9 comparisons and keep historical results with their original rules and seeds.

{repo}`Learning protocol <docs/learning-protocol.md>` · {repo}`Training history <docs/training-history-through-checkpoint08.md>`

## From manifest to result

The runner {repo}`validates the manifest <src/colonist_rl/v9_research.py::validate>`, {repo}`runs and caches board blocks <src/colonist_rl/v9_research.py::run>`, and {repo}`summarizes paired wins <src/colonist_rl/v9_research.py::summarize>`. The {repo}`runner tests <tests/test_v9_research.py>` exercise the workflow. Use the {repo}`research runner guide <docs/v9-research.md>` for cache and provenance details.

This checked-in manifest is a smoke test for the [experimental neural policy](neural.md) in the production market.

```{literalinclude} ../examples/neural-policy/manifest.json
:language: json
:caption: examples/neural-policy/manifest.json
```

Open the {repo}`smoke manifest in the repository <examples/neural-policy/manifest.json>` or compare it with the {repo}`AlphaBot confirmation manifest <docs/experiments/v10-external-benchmarks/alphabot/confirmation.manifest.json>`.
