# Does learned domestic trading earn the v7 default?

Registered on December 3, 2026 before scoring any new evaluation games. The common source is published main at `a691c401256c738205284ade398be7f0abc2c775` and its corrected Catanatron pin `ecf931181b9a65bb4116a2153fb78c16f1438e00`. The physically frozen primary board book SHA-256 is `fb1fdf715f6faba13f8aa9b2aeb5f75372b66d222a4b0221079104eae2688f0a`.

## Policies and assignment

- **B, protected.** Use the published v7 default constructor with its original protected trade pricing.
- **L, learned.** Use the merged optional v7 `LearnedTradePlanner()` with its fixed STAC price and partner model.
- **C, destination-aware.** Test whether the learned fallback should value cards that pay for its named settlement or connecting road. Preserve protected prices, the recipient and same-turn-finish safeguards, the exact legal menu and ordinary v7 play. Candidate design, development inspection and implementation must be frozen before scoring C on evaluation boards. No evaluation result may be used to fit coefficients or change the price rule.

Use one excluded smoke board, 16 development boards, 16 excluded pilot boards and 384 independent confirmation boards. The 384 main boards start at 199203000. All four focal seats play on each board. Even boards use three published v7 opponents and odd boards use one published v7, the ore–wheat–sheep specialist and the port specialist. Pair seats, clockwise lineups, layout, development deck and turn/steal-indexed chance. Each policy runs from setup to an actual winner with its own actions, real replies, history and regular observation-based tie breaking. Use the actor's own hand, observations and policy memory for all price decisions. Each turn has the same single eligible proposal window as the normal driver. Check every actual offer and action. Smoke and development are for implementation checks. Finalize candidate source before the pilot. Run confirmation regardless of pilot direction; no interim wins or threshold adjustments.

## Decision and uncertainty

Primary endpoint is full-game focal wins on all 1,536 confirmation assignments per arm. For L−B, C−B and C−L compute paired 95% percentile intervals from 20,000 bootstrap samples of complete four-seat boards. Also report a simultaneous 95% family via two-sided Bonferroni percentile intervals with quantiles 0.05/6 and 1−0.05/6. Effects are absolute percentage points of wins.

1. An eligible replacement must gain at least **4.0 points** over protected v7, have a simultaneous lower endpoint above zero, positive point differences in *both* hard lineups, and pass guard, legality and integration checks. Four points is about half the earlier v6 gain.
2. Choose C over the simpler L only if C also gains at least **2.0 points over L** with a simultaneous lower endpoint above zero. If C misses its incremental criterion, choose L if eligible. Otherwise retain B.
3. Before shipping a provisional winner, test deployment in which all three rivals already use that winner's pricing. Compare the winner to protected v7 across all seats on **96 additional untouched boards** 199204000–199204095. This estimates the effect of the focal player's choice at an adopted table. Use a two-sided paired whole-board 95% interval with 20,000 draws and require its lower endpoint to exceed **−4.0 points**, ruling out a material reversal at that table. An inconclusive deployment check leaves the price policy opt-in. This panel is never used to choose another challenger.

Report time spent choosing a proposal (median and p95), counted actual sends and acceptances, seat and pool breakdowns, gained/lost matched wins, and at least one first decision divergence per observed contrast. Record the exact settlement site named after the focal first setup road, how often it is claimed by the focal player and when, and whether a paid road following an accepted extra offer advanced the planned route. Time to arrival is descriptive and conditioned on success unless explicitly censored. Freeze and report weak proposals alongside favorable examples. Historical human agreement is a secondary diagnostic, never a substitute for counterfactual gameplay. Do not tune on held-out human boards or the adoption games.

The [previous v6 study](https://github.com/charlestang06/colonist-rl/blob/119db9e4845d4930355348bdf8363d50e0f0602b/docs/experiments/trade-pass-value/RESULT.md) gives the earlier comparison and datasets. This experiment evaluates v7's installed ordinary policy and trade methods.
