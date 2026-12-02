# Follow-up experiments for the Catan agent

Use the corrected simulator and preserve the current public turn planner as
the reference. Keep the planner and opponents frozen for comparisons. Use
separate board ranges for the four experiments and archive the exact
actions, source hashes, and outcomes where the study runners record them.

| Worktree branch | Board range | Experiment |
| --- | --- | --- |
| `cytang/wave2-incumbent-proof` | 169110000–169110031 | Run the planner with and without deterministic win search and route follow-through, in all four seats against three trading heuristics. Check same-turn proofs against the engine and record changes, win flips, and latency. |
| `cytang/wave2-mixed-table` | 169120000–169120015 | Repeat the two focal arms in all four seats against three heuristics and against a rotating table with one heuristic, one fixed finish policy, and one fixed expansion policy. Estimate the solver effect within each table and the difference between effects. |
| `cytang/wave2-disagreement-probe` | 169130000–169130015 for calibration; 169130100–169130111 for holdout | Capture exact trade, development card purchase, and pass disagreements between the current planner and short public search. Run paired continuations to the next own complete turn and test whether calibration action means or public search forecast them better. |
| `cytang/wave2-offer-support` | 169140000–169140011 | Compare the frozen heuristic offer generator with a recipe-aware generator. Keep responses frozen. Check how often the alternative generates an engine-affordable trade that makes a measurable difference in accept and reject continuations. |

Disable domestic offers in both policy win comparisons and in the
action-effect study. Vary domestic offers only in the offer-support
diagnostic. Treat a positive solver estimate on both lineups as
directional evidence of generalization and use board-paired intervals
to communicate uncertainty. Treat trade support and the action-effect
readout as prerequisites for more training or changes to the policy
defaults. If either diagnostic lacks support, report the count and keep
its proposed policy frozen.
