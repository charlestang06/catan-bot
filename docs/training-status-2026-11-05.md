# November 2026 training status

At this checkpoint, the fixed heuristic remained the provisional control. The raw public planner was the strength challenger. For subsequent decisions, use the [experiment decision log](experiments/DECISION-LOG.md) and [research roadmap](agent-research-roadmap.md).

| Comparison | Result and decision |
| --- | --- |
| Matched player screen | Heuristic 5/32, raw planner 15/32, neural parent 2/32. No arm passed the frozen selection rule. [Working-player card](working-player-card.md) |
| Native references | Raw won 32/128, VF 19/128 and AB 26/128. Both primary intervals crossed zero. Native references use privileged state. [Comparison](native-reference-results-2026-11-06.md) |
| Second settlement | The control won 19/64 versus 20/64 for raw against heuristics, and 32/64 versus 26/64 against VF. Higher mean VP missed the primary heuristic win gate. Move on to trade/pass diagnosis. |
| City before buying a card | The wrapper built 12/12 intended cities but won 11/48 versus 13/48 for raw. Keep it off by default. [Result](city-before-purchase-results-2026-11-06.md) |
| Production forecasts | V1 and v2 missed the 25 ms latency limit. V3 passed at 3.801 ms, then tied raw and static at 11/32 wins. Keep it experimental. [V3 result](public-one-round-resourcewise-v3-results-2026-11-06.md) |
| Student learning | The DAgger audit found three qualifying TRAIN disagreements and needed four. Point-affordance features changed zero of 2,000 validation choices. Both stopped before gameplay. [DAgger](student-dagger-audit-results-2026-11-06.md) · [Point features](point-affordance-results-2026-11-06.md) |

The trade/pass audit found 12 apparent misses in 32 selected historical student decisions. Nine came from two boards. Use these cases to investigate specific decisions. The sample cannot estimate a population error rate.

For checkpoint-level timing, interventions, recovery attempts and review receipts, read the full historical ledger locally:

```sh
git show 59e4362040ed:docs/training-status-2026-11-05.md
```

[Earlier training history](training-history-through-checkpoint08.md)
