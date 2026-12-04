# Predicting which seat can finish before v8's next turn

**Public scoring routes improved the estimated risk that a rival would win before v8's next turn.** Across 128 held-out boards, the route model had the lowest four-outcome log loss and the lowest any-rival Brier error. The simpler resource-and-turn-order model was slightly better at naming the eventual winner on the 84 turns on which a rival actually won. Lower is better for both probability errors. Tied rivals divide the winner-identification credit. [All results, fitted weights and lineup breakdowns](results.json)

| Forecast | Four-outcome log loss | Any-rival Brier error | Correct first-ranked rival, out of 84 |
| --- | ---: | ---: | ---: |
| Championship points and cards | 0.1191 | 0.02971 | 65 |
| Existing dice and geometry rule | 0.2402 | 0.03382 | 68 |
| Simulation-trained points and cards | 0.1120 | 0.02929 | 64.5 |
| Add public resources, production and seat order | 0.1015 | 0.02673 | 72 |
| Also model affordable scoring routes | **0.0916** | **0.02417** | 70 |

All 512 stock games reproduced, yielding 8,334 end turns. The 128-board test split had 2,069 end turns. The route model reduced log loss versus the resources-and-order model by 0.0100 (paired 95% interval 0.0038 to 0.0163), and versus the championship estimate by 0.0276 (0.0147 to 0.0424). The first reduction appeared separately against peers and in the mixed lineup. Ranked solely by the threat term in the released robber heuristic, the imminent winner received 62.5 of 84 possible credits. The robber policy also considers other features when actually choosing its move.

| Highest visible rival score | Observed wins before next own turn | Observed rate | Championship forecast | Scoring-route forecast |
| --- | ---: | ---: | ---: | ---: |
| 0–6 | 3 / 1,652 | 0.18% | 0.40% | 0.60% |
| 7 | 27 / 222 | 12.16% | 5.66% | 9.52% |
| 8 | 31 / 138 | 22.46% | 18.68% | 24.88% |
| 9 or more | 23 / 57 | 40.35% | 32.87% | 40.36% |

The seven-point group still had more immediate losses than the route model predicted. For application to a decision, compare the expected outcome after each legal choice on the same plausible hands and rolls. The game here is allowed to follow the existing policy. These held-out results measure prediction on its trajectories.

## Transfer to decisions made by people

Applying the same frozen forecast to the 12 historical STAC league games yielded 756 usable human end-turn views. On seven held-out human boards (430 views), the route estimate had log loss 0.0950 and any-rival Brier error 0.0286. The championship score-and-card estimate had 0.1189 and 0.0344. The route model identified the correct rival in 17 of 18 imminent-finish windows, versus 16 for the championship estimate. Those 18 windows cover **six game endings** from the perspectives of overlapping seats. In the highest-score holdout group, the model predicted 78.5% risk against three rival wins in nine windows. On the five development games, the championship estimate had lower log loss (0.0581 against 0.0627). The small number of independent games and incomplete native replay prefixes limit the inference. [Human transfer, coverage and calibration](HUMAN.md)

## Inputs and evaluation

Each example is the end of an actual v8 turn. A forecast assigns probability to four outcomes: v8 reaches its next own turn without an opponent winning, or the first, second or third rival wins before then. The probability of a rival finish is the sum of the last three. The evaluation keeps correlated turns from a board together and compares full probability distributions and winning-rival rankings. A table can thus improve its estimated danger while still choosing the wrong rival. [Design and splits](PROTOCOL.md)

| Forecast | Inputs |
| --- | --- |
| Championship | Turn-start finish frequencies from 105 human games, by visible VP and unplayed development-card count. |
| Dice and geometry | Earlier analytic formula using visible VP, card and resource counts, nominal production, and availability of a settlement or city. |
| Points and cards | Four-outcome model fit to simulated end turns using visible VP and unplayed-card count. |
| Resources and turn order | Adds public resource count, production and who gets the next roll. |
| Scoring routes | Further adds legal building and one-road award opportunities, Army eligibility, publicly possible card points, and an estimate of paying for a point before that rival acts. |

All three fitted models have a shared set of coefficients across opponents. Training minimizes four-outcome log loss. Each board contributes the same total weight. Validation selects a ridge penalty on a separate set of whole boards. The fixed human and analytic estimates are ordered clockwise so the same projected outcome cannot credit more than one winning rival. Each model is scored on the same final 128 boards. For calibration, the empirical rate and predicted risk average the individual turns in each visible-score band. For overall log loss and Brier error, average over turns within each board and then over boards. [Capture](capture.py) · [Fit and evaluation](score.py)

The route forecast draws hypothetical rival hands constrained by public totals and projects income through each rival's turn. It allows port conversion and estimates the value of one scoring build. The robber stays in place. On a seven the model credits zero production and carries the entire hand forward. Four of the 32 dice paths to the first rival, ten to the second and eleven to the third include a seven. The development pool uses all publicly played Knights but sees other spent cards only in the last 64 events available in the observation. Older public plays can consequently appear available again. Finite bank supply, further construction and trades can also change who wins. A factual forecast of the next winner leaves the effect of a particular steal or offer to a separate paired test.

From the repository root set `PYTHONDONTWRITEBYTECODE=1` and `PYTHONPATH=src:.`. Use `.venv/bin/python docs/experiments/v8-strategic-continuations/forecast/capture.py check` to verify the journal against all archived stock games. Use `replay` to reproduce two games in full and check the analytic comparison against the original implementation. Run `score.py check` in the same directory with the same interpreter to refit and reproduce the validation and held-out results. Each script accepts `run` to regenerate its corresponding artifacts.
