# What did the next human player buy after a road?

On 96 scorable road decisions from seven held-out STAC league games, the public forecaster’s most likely reply matched the next player’s purchase in **57/96** cases. A purchase-frequency benchmark learned from five other human games matched **40/96**. Five-class Brier fell from **0.7390 to 0.5821**. The paired 95% interval for the difference was **−0.2359 to −0.0853**, resampling whole games. Lower Brier is better. Each forecast used the road builder’s observation immediately after paying for the edge and one prospective roll. [Scores and counts](summary.json) · [Forecasts joined to actual human decisions](forecasts.jsonl.gz)

| First paid purchase on the next player’s turn | Held-out observations |
| --- | ---: |
| Ended the turn before making a paid purchase | 40 |
| Road | 27 |
| Development card | 17 |
| Settlement | 6 |
| City | 6 |

The model ranked the correct settlement vertex highest in all six settlement cases. In all six, the rival already had exactly one connected open settlement site. Choosing the highest-production connected site likewise scored six of six. The model predicted *both* the purchase kind and the exact intersection in three of six. For example, on turn 33 of `s2-league3-game1`, a road shortened the focal path toward 50. The model assigned about 79% probability to the next seat buying a settlement, with 21 its only connected site. That player built at 21. Three turns later, the same game produced the reverse error. A different rival had a single connected site at 50. The model gave settlement about 4% and pass 58%. That rival settled at 50. The human evidence supports predicting a purchase category more accurately than the frequency benchmark across this sample. Distinguishing among multiple legal rival settlements still requires other games. [Turn-level probabilities, vertices and labels](forecasts.jsonl.gz)

## Coverage and overlap

The original study nominated **97** held-out roads. Its eight-turn settlement endpoint scored **94**, excluding three nominations affected by a truncated record. All three have an observed next-turn purchase and can be scored here. Conversely, one of the 94 completed windows ended with the game before the next player made a decision. The one-turn test therefore has **96** labels. On the five development games, 60 of 61 nominations yielded a label, with one truncated before the rival purchase. Every nomination had public-compatible hand support. [Previous eight-turn cohorts](../../v8-destination-race/humans/README.md) · [Current enrollment and outcomes](summary.json)

Four human purchases were each predicted from two road observations, and one purchase was predicted from four. A player can buy several roads before passing. Retaining the **last** observation before each distinct rival purchase leaves 89 decisions. The forecast matched 53 against 36 for the benchmark. Brier was 0.5734 against 0.7490, with a paired game-level difference interval of −0.2587 to −0.0906. [Distinct human decisions](summary.json)

Only **four** scored held-out roads preceded the archive’s first ambiguous private event in their game. On those four the forecaster and benchmark both matched three purchases. The model’s Brier was 0.3476 against 0.5288, with a game-level difference interval from −0.8928 to +0.6417. One of those four cases was turn 8 in `s2-league1-game1`: the model assigned 80.6% to a development card, and the next player bought one. Most scores therefore depend on the native reconstruction of player-visible inventories after earlier private events. The seven archived games do not measure wins against these players. [Replay reconstruction and data terms](../../../../datasets/stac-decisions-v1/README.md) · [Strict-prefix outcomes](summary.json)

## Reproduction

The script verifies published decision and label checksums, joins the exact road IDs, and checks the previous paid action before forecasting. Development frequencies use one pseudocount per purchase class. Development-card plays, domestic or maritime trades, and free roads can precede the first paid purchase. The script compares every forecast and summary with the stored evidence. [Study protocol](PROTOCOL.md) · [Implementation](study.py)

```sh
.venv/bin/python docs/experiments/v8-rival-purchase/humans/study.py check
```
