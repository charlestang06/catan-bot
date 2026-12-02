# Opening placement and strategy experiments

The immediate-win guard is the clearest tactical improvement. Knight and
city play is the most promising fixed continuation from this wave. A
fixed recipe-aware placement rule beat the learned placement ranker in
wins and final points. The experiments completed 1,728 game runs across
training, holdout, and the two sensitivity panels. Historical replays
and off-panel smoke runs are reported separately.

| Experiment | Full-game result | Interpretation |
| --- | --- | --- |
| [Immediate-win guard and full search](IMMEDIATE-WINS.md) | Raw 19/64, immediate guard 20/64, full search 21/64. Each layer gained one paired win with zero losses. | The immediate guard took every audited one-action win on its trajectory. Full search independently verified 24 multi-action proofs and added a separate two-road win. |
| [Development-card purchase gate](BUY-GATE.md) | Gate 16/64 vs raw 14/64 against three heuristics, then 10/48 vs 13/48 against heuristic, finish, and expansion. | Changed games tended to score less through the next turn. One override found an urgent settlement. Another missed a Knight that would take Largest Army. Park the frozen gate. |
| [Road, Knight and city, and expansion portfolios](PORTFOLIOS.md) | Knight/city 17/48, selector 15, raw 14, expansion 11, road 10. The [same-guard raw control](PORTFOLIO-GUARD-CONTROL.md) won 15/48. | Knight/city gained 11 and lost nine paired games against guarded raw, a +4.17 percentage point estimate with a 95% board interval of −18.75 to +27.08 points. The selector tied guarded raw and chose road zero times. |
| [Initial settlement ranker from terminal outcomes](PLACEMENT.md) | Raw 21/64 with 6.83 mean VP, learned 20/64 with 7.36 VP, fixed recipe 23/64 with 7.61 VP. | The ranker learned from 384 full-game branches on 24 training boards. The fixed recipe had the better point and win readout on held-out play. |
| [First-settlement recipe ablation](FIRST-PLACEMENT-ABLATION.md) | On 12 other boards, raw 18/48, recipe first only 21/48, recipe at both placements 20/48. | Recipe at both placements again had the highest final VP. First only had the most wins in this panel. Both matched win intervals include zero. |

## What the strategies actually did

All portfolio arms shared both initial settlements and roads. The
Longest Road specialist held the award at some point in 40 of 48
games, versus 16 for raw, and built 45 cities versus raw's 71. It
won ten games. Knight/city held
Largest Army in 24 of 48 games, versus 13 for raw, and won 17.
The strategy choice based on opening features mostly chose raw
(32 starts), then Knight/city (11) and expansion (5). Its held-out
win-forecast Brier score was .208, versus .203 for predicting the
training win rates of the fixed arms.

Placement features used public joint production, including shared
number tokens, relative scarcity, port rates, second-settlement
initial cards, and access to city, road, settlement, and development
recipes. The 384 branches played actual corrected-engine games from
the exact settlement menu. On board 169180106 in seat 0, the learned
second placement preserved the opening's road funding capacity and
added ore. It won while the planner finished at four VP. On board
169180100 in seat 1, a learned second placement removed all ore
production, and it finished six VP in a match the planner won.
Each action's training label had one sampled future, and the
second-stage ranker trained on the incumbent's first placements.

## Next comparison

Use a shared immediate-win guard for the next study. Compare the
first-placement recipe rule and guarded raw over a larger panel that
includes mixed opponents. Keep Knight/city as a fixed challenger.
For the next learned selector, branch each nominated placement through
the rest of setup and run the same completed opening with each
continuation under several chance streams. Train on both settlement
stages reached by the resulting policies. Then compare placement-only,
routing-only, and their combination on fresh boards. This will test
whether resource combinations change which strategy works.

## Reproduction

The [study plan](../../superpowers/plans/2026-12-02-catan-opening-strategy-wave.md)
records the split schedules and pre-holdout controls. Each study report
links to its executable recipe. The local `runs/opening-strategy-wave/`
archive contains the exact actions, board outcomes, frozen parameters,
source bindings, verification receipts, and `STUDY-MANIFEST.json`.

Verification checked 356 archived files, 124 disjoint board IDs
across primary roles, and the exact board reuse of the portfolio
guard control. The final branch includes the repository's later
replay-fixture cleanup. Each run retains its original source binding.
