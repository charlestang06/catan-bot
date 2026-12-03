# Learning when to pass on a fallback trade

The decision starts with the offer the frozen learned price scorer would send after the protected planner passes. The candidate keeps that price and recipient. It suppresses the offer only when its estimated effect on the focal player's win probability is negative and its estimated effect on the recipient's win probability is positive. An exact zero on either side preserves the offer. Guarded v5 proposals and known same-turn wins remain the responsibility of the calling policy. [Frozen specification](protocol.json) · [Runtime implementation](pass_model.py)

## Where the targets come from

The study assigned one focal player to each of 96 fresh development boards. The schedule balanced seats within the three-planner and mixed specialist pools. The learned scorer played the factual trajectory from setup. We counted every fallback it would actually send after the finish and recipient checks. In parallel, the older championship scorer priced the same menu. We partitioned the eligible offers according to whether the two scorers chose the same resource terms and recipient. The smallest hash of board, seat, stratum and turn selects one opportunity from each nonempty group. Its fitting weight is the number of eligible offers in that group. This gives late offers and ordinary agreements a route into training. Outcomes are absent from the sampling rule. [Development boards and tapes](boards.json) · [Sampler](collect.py)

Each sampled state contains the public focal observation, the legal offers from both scorers, the observed prefix hash and the two counterfactual outcomes under four future tapes. Sending asks the actual opposing policy to accept or decline. Passing consumes the proposal window. Both branches then use the learned policy to a terminal winner. The initial hand and pieces are identical. The remaining deck is re-shuffled from its undrawn cards, common-turn dice are indexed by turn, and robbery randomness uses turn and ordinal. A common public-state seed supplies randomized heuristic tie breaks. No simulator hand other than the focal player's own hand enters the feature vector. A rejected offer still appears in observations as a public event. [Gameplay coupling](../gameplay/coupling.py) · [Development positions and outcomes](development.jsonl.gz)

For each target player, take the signed difference between their terminal win indicators on the two branches and average over that origin's four tapes. The recipient target always names the player from the learned proposal, including on the pass branch. These are one-offer effects with learned pricing thereafter. Applying the fitted gate throughout a game can change which later states it visits. The prospective full-game test evaluates that change separately.

## What the model knows

The two outputs share nine pre-offer features. The focal features describe public points, whether the exchange newly funds the development card recipe, the progress toward an available point-building recipe, and the opportunity to connect a settlement by buying a road. The last feature values the best newly reachable site by unblocked dice pips and the fraction of the settlement cost retained after paying for the road. The recipient features describe their public lead, the share of public-compatible sampled hands that can pay, and the changes in point-building capacity, development-card affordability and point-recipe readiness among those possible payers. The hand sampler uses public resource totals and per-card bounds. These hand shares are model inputs and are not calibrated chances of acceptance.

Weighted ridge regression estimates the two terminal win differences independently. It standardizes each feature using only its training games and fits an unpenalized intercept. The slope penalty is fixed at 0.5 in a weighted-mean-squared-error objective. A six-fold board split provides out-of-fold development diagnostics alongside the full fit. The fitting procedure and the strict sign test were fixed before collecting development labels. [Fit procedure](fit.py) · [Learned coefficients](coefficients.json) · [Development diagnostics](development-results.json)

## Development result

The 96 boards contained 512 eligible fallback offers. The two scorers agreed on 425 prices and recipients and differed on 87. Sampling retained 95 agreement positions and 57 disagreement positions. The four futures per position supplied 608 send/pass pairs and 1,216 terminal continuations, with 22,762 common-turn dice checks. The fitted gate would pass at six of the 152 sampled positions, representing 27 of the 512 opportunities after weighting. [Development results](development-results.json)

Six-fold out-of-board prediction gave little evidence that the model could identify profitable passes. The focal root-level RMSE was 0.1689 compared with 0.1691 for predicting the training-fold average. The recipient RMSE was 0.1420 versus 0.1408. In the 10 out-of-fold pass positions (37 weighted opportunities), the forecast estimated send-minus-pass at −1.12 percentage points for the focal player and +0.70 for the recipient. Observed differences were +0.68 and −0.68 points. Six of those ten offers would have been accepted. Four future tapes per root and this small selected subsample limit the precision of the estimates. The stricter test applies the same full-fit coefficients to fresh simulation boards. [Out-of-fold predictions and an example](development-verification.json)

### Rejected offers and residual policy state

Of 300 paired futures whose offer was declined, 298 had the same terminal winning player after sending and passing. The other two occurred at turn six on boards 199103008 and 199103024. In both cases seat three's early-city-saving policy counted its reply on seat one's turn as a post-roll turn. The pass branch had no corresponding observation. On turn 20, the recipient's ordinary economy proposed buying a development card on both branches. The recipient had recorded six rolled turns after declining and five after passing. Its saving window expired in the first branch, and it purchased the card. In the second branch it saved and ended its turn. The choices diverged after 50 and 43 identical subsequent actions respectively and with an identical public strategic-state tie seed. These are effects of the responding policy's persistent state. [Replayed states, actions and terminal traces](rejected-pairs.json)

In a post hoc sensitivity check we assigned zero transfer effect to every refusal and repeated the fixed ridge fit on development. Two focal labels changed and one recipient label changed. The full-data mean predicted send-minus-pass effect moved −0.293 points for the focal player and +0.146 points for the recipient. One of 152 development decisions switched from send to pass, raising the count of weighted pass opportunities from 27 to 32. Five out-of-fold decisions changed, raising the weighted count from 37 to 52. The held-out study uses the original locked coefficients. [Sensitivity and coefficient changes](refusal-sensitivity.json)

## Reproduce

Use the repository's locked Python environment with the archived v5 source as in the [previous study](../../trade-build-value/REPRODUCE.md). From the repository root run the commands below. Worker checkpoints live in a directory keyed by the frozen manifest. The saved data include public observations and paired terminal outcomes for every selected position.

```sh
p=docs/experiments/trade-pass-value/model
export PYTHONPATH="$PWD/runs/second-tournament-replay/policy/src"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$p/collect.py" freeze
.venv/bin/python "$p/collect.py" smoke
.venv/bin/python "$p/collect.py" development --workers 3
.venv/bin/python "$p/fit.py"
.venv/bin/python "$p/verify_model.py"
.venv/bin/python "$p/rejected_pairs.py"
.venv/bin/python "$p/refusal_sensitivity.py"
```

The verifier independently fits an augmented least-squares system, reconstructs every feature from the stored actor observation, recomputes the two terminal targets, and checks that irrelevant offer IDs and observation version/event metadata leave the decision unchanged. [Verification receipt](development-verification.json)
