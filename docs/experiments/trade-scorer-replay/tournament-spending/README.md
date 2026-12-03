# What did the active player build after a tournament trade?

On 415 completed domestic exchanges from 35 held-out Champs Season 35 Division 1 boards, a model using the exchanged resources and the active player's public history predicted the next build or development purchase correctly **225 times (54.2%)**. Exchange terms alone gave 173 correct predictions (41.7%). The complete model lowered average log loss by **0.191 nats per trade** with a 95% whole-board bootstrap interval of **0.147 to 0.235**. This is an exploratory split within a previously studied tournament. [Frozen protocol](protocol.json) · [Split and source checksum](split.json)

| Prediction on the 35 evaluation boards | Log loss in nats | Top-one accuracy |
| --- | ---: | ---: |
| Development class frequencies with smoothing | 1.560 | 113/415 (27.2%) |
| Outgoing and incoming resource counts | 1.433 | 173/415 (41.7%) |
| Resource counts and eight public history features | 1.241 | 225/415 (54.2%) |

The two fitted predictors use multinomial logistic regression with the same fixed L2 penalty. The ten price features count each resource on each side from the active player's perspective. The eight additional features count the actor's own rolls, post-setup roads, current settlements, cities, development purchases, cards publicly received this turn, earlier builds or purchases this turn and earlier exchanges this turn. These values are fixed when the current exchange completes. [Fitted weights and feature order](parameters.json)

| Subsequent observed action | Trades | Predicted count | Precision | Recall |
| --- | ---: | ---: | ---: | ---: |
| Road | 113 | 118 | 54% | 57% |
| Settlement | 105 | 125 | 57% | 68% |
| City | 44 | 45 | 49% | 50% |
| Development purchase | 95 | 89 | 51% | 47% |
| No build or purchase before turn end | 58 | 38 | 61% | 40% |

The complete predictor gained 12.5 percentage points of accuracy over terms alone (95% board interval 7.7 to 17.4). Its log-loss improvement over the frequency prior was 0.319 nats (0.262 to 0.376). Terms alone improved on that prior by 0.128 nats (0.092 to 0.167). The model identified only 23 of the 58 exchanges followed by no further build or purchase. Class-specific metrics for both references and the three confusion matrices accompany the paired estimates. [Full results](summary.json)

## Coverage and label meaning

The serialized public feed has 1,366 completed domestic exchanges on 105 boards. The stable ID hash assigned 950 exchanges on 70 boards to development. Of 416 exchanges on 35 evaluation boards, 415 qualified. One occurred on a terminal turn with no explicit end-turn event. All 1,365 retained exchanges had two usable baskets, a single verified active roll, an explicit turn end, and the active player as a participant. Zero exchanges were excluded for an unsupported turn, ambiguous price, pre-roll timing or unidentified participant. The extractor verifies each active seat from the snake opening, turn order, roll and end-turn actor. All retained source rows happened to list the active seat first. [Archive and collection method](../../tournament-replays-2026-12-02/REPRODUCE.md) · [Serialized public facts](../../tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz)

A target is the active seat's **first later** road, settlement, city or development purchase before turn end. It includes roads built with a Road Building card. Several trades can precede the same build, and other actions can intervene. The fifth class records an explicit end to the turn before any such spend. The estimated probabilities describe actions following realized deals. The records supply no counterfactual for what the player would have built after declining a deal, and no denominator for estimating offer acceptance.

There were 748 distinct qualifying trade turns in development and 340 in evaluation. As a dependence check, evaluating the first deal on each of those 340 turns gave 55.9% accuracy and a 0.171-nat log-loss improvement over the terms-only predictor (0.138 to 0.204). The frozen model was reused. All intervals resample 35 whole boards, retain within-board events and recompute the trade-weighted difference over 20,000 paired draws. Participants can recur across boards, and this split estimates performance on other boards in the same event.

## One recorded decision

On turn 11 of replay `-Npe5QNXHVSWhT2Mj-KF`, seat 3 paid two sheep to seat 1 for one wood at event 78. Seat 3 built a road on event 79 and ended the turn on event 80. The terms-only model gave a road 27.2% probability. The model with history raised that probability to 30.7%, while giving settlement 31.5%, its top choice. The frozen selection rule used replay ID and source index. Event indices are zero-based. [Public replay](https://twosheep.io/replay/-Npe5QNXHVSWhT2Mj-KF)

## Reproduction

Run from the repository root with the project Python environment and NumPy. This reads the committed archive and frozen protocol and split. It reconstructs the targets and inputs, fits both models on development boards, and regenerates the parameter file and summary.

```sh
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python docs/experiments/trade-scorer-replay/tournament-spending/study.py
```
