# Who will accept the same price?

The learned policy first decides whether to send an offer and chooses exactly what to pay and request. The recipient model may redirect that same price to a different eligible player. It does so only when the estimated acceptance probability improves by at least ten percentage points. Every alternative passes the native offer validator and recipient-finish screen. The native protected price and same-turn win checks run before the new model can act. All ordinary actions come from the installed v7 planner. [Frozen model specification](protocol.json) · [Evaluation rules](../partner-evaluation/PROTOCOL.md) · [Policy](policy.py)

The development set consists of 64 new simulated boards, each with one focal seat playing the installed learned proposer from setup through a terminal winner. Both opponent lineups appear equally often at each seat within each split. All labeled offers on the first 48 boards form the fit. The last 16 boards measure out-of-board choice and probability accuracy. The excluded smoke board exercises the counterfactual mechanism. [Physical board assignments and chance](../partner-evaluation/boards.json)

At each actual learned fallback, the collector asks every safe eligible recipient the same question. An in-process copy of the referee enters the native trade-response prompt with that exact price. The responding policy starts from its own warmed state and sees the legal menu and private hand it would receive as a player. An unaffordable price produces a rejection. The authentic game continues with the original learned partner. Its actual reply must match the recorded cloned reply every time. The saved files contain the focal observation and each recipient's simulated reply. `can_actually_pay` is a label checked by the verifier. [Collector](collect.py)

The seven model inputs describe the price and public evidence. They include the learned ranker's clipped expected count for the requested card, the share of public-compatible hands able to pay, and the share that can pay while preserving or improving the recipient's visible build-recipe utility. They also include the mean utility change among possible payers, scarcity of the offered resource, the recipient's card count and public score. The native sampler counts all integer hand compositions allowed by the public lower and upper resource bounds and total card count. It uses every feasible composition when there are at most 96. For larger ranges it samples 96 evenly spaced ranks from the complete set. The payer and recipe features use the fractions of these sampled hands. They approximate the corresponding full-range fractions on larger hands. The sampled compositions also carry equal weight even when their real-world probabilities differ. The model standardizes features from the fit boards and fits a logistic regression with a unit slope penalty and a free intercept. Each factual offer contributes total weight one across its safe recipients. [Fit and source lock](source-lock.json)

The comparison includes the original learned choice, a rule maximizing the recipient's expected availability of the requested card, and the best acceptance available among all allowed partners according to the cloned replies. The availability control keeps the original partner in a tie. Brier scores give each origin equal weight and give each candidate recipient equal weight within its origin. The constant probability is the fit-set weighted acceptance fraction. Each uncertainty draw resamples complete boards with all their price rows and labels. Public resource feasibility can correctly predict a refusal even when the recipient's exact cards are unknown at dispatch. The observed replies are from the configured v7 and specialist simulation opponents. The tournament-trained resource price remains fixed.

## Held-out development verdict

On 76 fixed resource exchanges across 16 unseen development boards, the native learned recipient accepted 36 offers and the new recipient accepted 52. The paired improvement was **+21.05 percentage points** [95% whole-board interval **+13.41, +29.23**]. The policy changed 22 partners, converting 16 refusals to acceptances. The other six changes yielded the same reply. In 24 positions all safe recipients declined the price. The new policy found an acceptor in every other position in this sample. The result met both criteria to advance to a separate full-game test. [Validation metrics and calibration bands](validation-results.json) · [Paired recipient labels](validation.jsonl.gz)

| Public decision rule | Training, 231 offer origins | Validation, 76 offer origins | Validation Brier, 152 safe alternatives |
| --- | ---: | ---: | ---: |
| Native learned recipient | 116 accepted | 36 accepted | — |
| Largest requested-card availability | 116 | 36 | 0.3577 |
| Fitted recipient model | 154 | 52 | 0.0315 |
| Public nonworsening-recipe share | 152 | 52 | 0.0377 |
| Fixed training acceptance probability | — | — | 0.2497 |
| Any safe recipient accepts | 160 | 52 | — |

Across all 228 possible recipient names at these 76 offers, the original public safety screen ruled out 76 because those players could not hold the requested card. Of the 152 included named offers, 82 were accepted, 55 were voluntarily declined and 15 were declined because the recipient actually lacked the cards. The public observer could not rule out those last 15 hands before sending. [Every candidate, exclusion and refusal](eligibility.jsonl.gz) · [Exclusion totals](eligibility.json)

The raw public hand/recipe share explained most of the gain. A secondary comparison specified from the fitting data used that one feature directly with the same switching margin. It made a different choice from the fitted scorer at three validation offer windows and had the same number of acceptances at each. The calibrated Brier improvement over the raw recipe share was 0.0062 [paired interval for fitted minus raw, −0.0121 to +0.0022]. The full-game candidate was frozen before examining these validation outcomes. [Secondary comparison](recipe-control.json) · [Fit and frozen parameters](coefficients.json)

On validation board 199205048 at turn 34, seat one wanted to give a brick for a wheat. The original scorer chose seat two, whose cloned native policy declined. The model assigned seat two a 1.3% chance of accepting and seat four a 96.1% chance. Seat four accepted the exact same price in its independent native response. The separate full-game comparison follows these interventions through ordinary play and the eventual winner. [Public observation and all alternatives](validation.jsonl.gz)

The independent full-game test retained learned pricing with its original recipient choice. [Decision, matched wins and changed offers](../partner-evaluation/README.md)

## Reproduce

Set the native runtime as in the [v7 game runner](../games/README.md). Run from the repository root. The fitter refuses a changed coefficient file, and the scorer reads validation only after training has produced the coefficient artifact.

```sh
p=docs/experiments/v7-trade-promotion/partner
export PYTHONPATH="$PWD/runs/v7-trade-promotion/native/src"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$p/collect.py" smoke
.venv/bin/python "$p/collect.py" fit
.venv/bin/python "$p/fit.py"
.venv/bin/python "$p/collect.py" validation
.venv/bin/python "$p/score.py"
.venv/bin/python "$p/verify.py"
.venv/bin/python "$p/recipe_control.py"
.venv/bin/python "$p/eligibility.py"
```
