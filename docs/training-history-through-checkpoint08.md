# Training through checkpoint 08 · November 5, 2026

The learner had yet to demonstrate a win advantage over the fixed heuristics. Completed gameplay in this ledger used Catanatron 3.2.1. The first targeted 3.3 run stopped before evaluation. Read the [later status](training-status-2026-11-05.md) for the recovery and subsequent games.

- **Imitation.** Both seeds of the two-epoch pilot won 0/8 games. After twenty phase-balanced epochs, both won 0/16. Higher VP alone did not justify promotion.
- **Student-state collection.** The first acquisition was partial. Its incomplete pairs were excluded from strength comparisons. Later targeted supervision improved selected action agreement, with mixed or worse full-game results. Retain the FULL15 parents for those comparisons.
- **Planning and PPO.** The public turn planner, current-history PPO collection and value-head warmup passed engineering review. Sustained PPO had yet to run. The historical acquisition and scaling proposals were superseded by the [research roadmap](agent-research-roadmap.md).

For the original benchmark tables, source pins, checkpoint sequence and review notes:

```sh
git show 59e4362040ed:docs/training-history-through-checkpoint08.md
```
