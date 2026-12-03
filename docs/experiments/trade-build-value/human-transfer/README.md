# Does the championship next-build forecast transfer to another human league?

On seven STAC league boards, the championship history model matched **21 of 56** post-trade outcomes. A model using just the price matched **27 of 56**. These are actual completed trades, followed to an explicit end of the active player's turn. Both scorers used the same observed price and all 56 actor histories were complete. In the original championship event the history model was ahead, 225/415 versus 173/415. [Frozen transfer plan](../diagnostic-protocol.json) · [STAC predictions](holdout-predictions.jsonl.gz) · [Championship results](../../trade-scorer-replay/tournament-spending/README.md)

| STAC evaluation | Correct | Mean log loss, nats | Multiclass Brier score |
| --- | ---: | ---: | ---: |
| Championship development class frequencies | 17/56 | 1.583 | 0.789 |
| Terms only | 27/56 | 1.427 | 0.722 |
| Terms and public history | 21/56 | 1.517 | 0.762 |

History minus terms had a paired log-loss difference of +0.090 nats with a 95% whole-board interval of −0.113 to +0.276. Its accuracy difference was −10.7 percentage points [−26.9, +8.5]. Restricting to one trade per turn retained 55 observations and gave 20 and 27 correct respectively. Across the separate five STAC development boards, history got 18/46, terms got 13/46 and class frequencies got 16/46. All model coefficients came from the earlier championship fit. [Evaluation, confusion and calibration bins](holdout.json) · [Development](development.json)

The history model assigned a total of 21.4 expected settlements and 4.5 expected turns ending without a purchase. There were 13 settlements and 11 such turn endings in the records. At event 43 of Season 1 League 2 game 2, seat four gave two wheat for one wood and immediately built a road. History predicted settlement; terms alone predicted road. At event 89 of the same game, seat two gave wheat for sheep and built a settlement. History picked settlement and terms picked a development purchase. Source event and outcome indices, prices and pre-action inputs are included for every trade in the predictions file.

## What the actor could afford

In an exploratory check after scoring the transfer, the most probable history-model outcome was an immediately unavailable purchase on 36/56 exchanges. Comparing options the actor could fund at that instant, together with the option to end without a purchase, recovered **39/56** historical outcomes for history, **33/56** for terms and **28/56** for class frequencies. This uses the actor's actual hand, piece stock and legal placement geometry. The championship feed alone does not expose the hand. The ranking experiment tests the effect on wins separately. [Affordability results](affordance-check.json) · [Follow-up gameplay protocol](../affordable-forecast/protocol.json)

The affordability check increased the history model's correct count on each of the seven games. The pooled gain was 32.1 percentage points, with an exploratory whole-game interval of +14.3 to +50.9. With both models restricted to affordable choices, history beat terms on five games and tied on two, a gain of 10.7 points [+4.1, +21.7]. The hypothesis came from inspecting these seven games. These intervals describe variation within that sample. [Per-game counts and paired comparisons](affordance-check.json)

Eleven of the observed purchases lay outside that immediate set. In Season 2 League 3 game 5, seat four gave ore for sheep at event 168, ore for brick at 169, and made two bank exchanges before building a settlement at 172. The eventual purchase could not yet be paid for immediately after either domestic exchange under the frozen checks. A probability model that puts zero weight on such outcomes can incur infinite log loss across the whole panel. The conditional log losses in the exploratory JSON use only the 45 supported records. Report all 56 when comparing top choices.

## Coverage and reproduction

Each tracker receives only the seat's own chronological ordinary pre-action observations. Label extraction is a separate forward read over verified source actions. A closed turn can include further trades and card plays, including a free road. All 56 recorded evaluation and 46 development exchanges reached a verified same-turn label. The seven STAC boards were previously examined for proposal and ordinary decision agreement. They belong to a different league from the 70 championship boards used for training.

From the repository root with the frozen v5 interpreter environment in the [study guide](../REPRODUCE.md):

```sh
study=docs/experiments/trade-build-value
.venv/bin/python "$study/human_transfer.py" development
.venv/bin/python "$study/human_transfer.py" holdout
.venv/bin/python "$study/affordance_check.py"
```
