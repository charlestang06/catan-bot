# Human trade agreement on held-out boards

The road candidate and learned fallback each reproduced three of 18 actual directed proposals, including the exact price and partner. The frozen v5 proposer reproduced one. Each improvement came from two boards. The seven-game paired 95% bootstrap interval for each absolute difference of 11.1 percentage points runs from 0.0 to +28.6. These observations cover recorded human choices. They cannot determine whether a person would accept a different price or whether the resulting game would be won. [Held-out results, per game and timing](holdout-human-offers.json) · [All held-out predictions](holdout-offer-predictions.jsonl.gz)

| Human comparison | Opportunities | v5 | Road candidate | Learned fallback |
| --- | ---: | ---: | ---: | ---: |
| Directed human offer, exact terms and partner | 18 | 1 | 3 | 3 |
| Directed human offer, terms alone | 18 | 2 | 4 | 5 |
| Issued an offer at the observed directed request | 18 | 8 | 12 | 16 |
| Exact human request at a first native proposal window | 16 | 1 | 3 | 2 |
| Exact terms and partner of the next completed domestic exchange at a first window | 49 | 1 | 3 | 2 |
| Issued an offer across all first windows | 436 | 95 | 147 | 207 |
| Matched an actual voluntary accept/reject response | 56 | 45 | 45 | 45 |

In Season 2 League 1 game 1, seat four held one wood, one sheep and two wheat. At wire line 756 the player gave one wheat to seat two for one brick. The exchange executed at SQL action 49 and the player immediately built road 18. The road candidate reproduced the price and counterparty. V5 abstained. The learned fallback requested brick from the same seat and offered sheep. The other newly matched road-candidate proposal, in Season 2 League 3 game 5, also preceded a road on the next action.

All three models inherited the same recipient policy. They accepted 45 of 54 recorded accepts and rejected zero of the two observed voluntary refusals. Always accepting matched 54/56 and the card-count rule matched 53/56. The two refusals leave considerable uncertainty about rejection behavior. A next build, end-turn or cleared offer is never a negative reply label.

## Panel and controls

Seven full games were assigned by board before any new model scores. All seven supplied directed proposals, and all model calls used exact shared native actor observations, including own private hand, legal menu, actor-visible history and public beliefs. Six games reconstructed to terminal. The final incomplete prefix ended when the recorded game switched players without a roll. All 900 verified normal post-roll opportunities were scored. The driver could send an offer at 436 first windows; 49 of those were immediately followed by a completed domestic exchange. The 18 eligible direct requests and 56 explicit replies are separate, overlapping views of the same historical games. Whole-game resampling retains all correlated decisions per board. [Split](../../../datasets/stac-decisions-v1/split.json) · [Coverage and source exclusions](../../../datasets/stac-decisions-v1/holdout/manifest.json) · [Frozen gameplay and human protocol](protocol.json)

Both alternatives preserved every incumbent proposal. Their ordinary planner actions agreed and remained legal throughout the recorded prefix. On the five development boards the respective exact proposal counts for v5, road, and learned fallback were 2/20, 2/20 and 4/20. [Development results](development-human-offers.json)

## Reproduce

Use the frozen v5 environment described in the [dataset card](../../../datasets/stac-decisions-v1/README.md). Run from the repository root. Model and data checksums are verified before scoring. The CLI writes aggregate estimates and compact predictor outputs by decision. Wall-clock timings vary with host load.

```sh
study=docs/experiments/trade-scorer-replay
export PYTHONPATH="$PWD/runs/second-tournament-replay/policy/src:$PWD/$study"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
.venv/bin/python "$study/human_offers.py" --partition development --out runs/trade-human-reproduction
.venv/bin/python "$study/human_offers.py" --partition holdout --out runs/trade-human-reproduction
```
