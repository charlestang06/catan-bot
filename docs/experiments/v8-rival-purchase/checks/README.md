# How well does the planner predict the rival’s next purchase?

On 32 held-out four-player boards, the forecaster identified the next purchase type or pass in **173 of 249 decisions (69.5%)**. A frequency benchmark trained on 16 different boards got 144 right. The board-paired 95% interval for the after-minus-before difference was −0.0465 to −0.0026. The forecast supported all 249 labeled decisions. [Metrics by decision](metrics.json) · [Individual forecasts and outcomes](purchase-predictions.jsonl.gz)

| Previous focal decision | Decisions | Development frequency Brier | Before the decision | After the decision | Correct top choice after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Paid road | 130 | 0.728 | 0.499 | 0.497 | 78 |
| Accepted incoming trade | 6 | 0.707 | 1.234 | 0.313 | 4 |
| Rejected incoming trade | 113 | 0.452 | 0.285 | 0.285 | 91 |

The update mattered most when resources changed hands. On board 811413009, accepting the offer changed the predicted purchase from passing to settlement 13, which the rival then built. These are predictions of the observed continuation in native v8 play. [Board decisions and public views](holdout.jsonl.gz) · [Enrollment rules](PROTOCOL.md)

Exact-site ranking was more reliable than predicting that the rival would spend on a settlement at all. Of 26 actual settlements, the forecaster ranked the correct vertex highest among settlement options 24 times. Aggregate accuracy depends on which decisions a table presents. [Public data and five-way outcomes](purchase-predictions.jsonl.gz)

## The historical wheat-for-wood offer

Seat 2 had one connected port and needed wood. Conditional on the offered wheat, the public estimate for it settling or blocking site 47 rose from 0% to 91% if the trade went through. The road-only version retained the original purchase. The four continuations share a single selected position. [Full native branches](site47.json) · [Original spending decision](../../v8-destination-race/spending/README.md)

The current v8 already rejects this same archived offer under its separate trade eligibility rule. The historical improvement therefore earns no additional win against the newer release. The fresh paired games use that newer player as their control. [Public offer regression](../../../../tests/test_rival_response.py) · [Competitive protocol](../arena/PROTOCOL.md)

```sh
.venv/bin/python docs/experiments/v8-rival-purchase/checks/reproduce.py check
.venv/bin/python docs/experiments/v8-rival-purchase/checks/reproduce.py replay
```
