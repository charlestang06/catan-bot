# V10 trading experiment

The candidate prices up to three submissions with a choice of request, payment, and audience after a refusal. On a 54-position city-funding probe it paid 1.34 cards per ore and funded 40 cities. Pinned V9 paid 1.64 cards per ore and funded 41. This probe uses constructed buyer positions and scripted seller responses. Production game outcomes are measured in the full V10 comparison.

## Candidate

When pinned V9 finds a legal, worthwhile opening quote, the candidate considers prices for the same set of physically available purchases. Holding and maritime trades set the buyer's outside option. It compares up to five candidate quotes over the remaining submission budget. Refusals inform the willingness estimate for subsequent prices involving the same requested basket and payment currencies. A successful partial deal earns credit for a possible second purchase from a different supplier, using the buyer's remaining hand, the second seller's estimated willingness, and the cost of helping that seller. Offering stops if further negotiation has no positive estimated value. Each actual response or settlement leads to a new calculation. The model uses a single estimated acceptance probability for each seller and basket and approximates dependencies among sellers. It projects one additional successful deal after an acceptance.

On an incoming offer, the candidate reconsiders an incumbent rejection when accepting newly funds a point build for us. It estimates whether declining would still leave the proposer able to fund each newly affordable point build through maritime exchange, checking public port rates and a lower bound on bank stock. The exchange must enable a point build in at least half of the sampled proposer hands and preserve the same maritime alternative in every such hand. A certain one-build win guard still vetoes the deal. The seller sees its directed offer and public information. This test models maritime substitutes. It leaves possible trades with other sellers unpriced on the recipient side. [Policy](../../../src/colonist_rl/v10_trade.py) · [Focused tests](../../../tests/test_v10_trade.py)

## Price and purchase probe

The 54 cases cross one or two missing ore, three wood-and-brick budgets, three distributions of ore among sellers, and three schedules of one- or two-card reservation prices. All three policies use the pinned whole-hand V9 player, the same position, a maximum of three submissions, and known seller stocks. Each seller accepts an affordable offer that clears its reservation price. The buyer picks the first willing seller in its ordered audience and stops once a city is funded. The probe ends at that purchase or the end of negotiations. It has no terminal game outcomes.

| Policy | Cities funded / 54 | Ore acquired | Cards paid per ore | Submissions | Partial purchases left unfinished |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pinned direct pricing | 41 | 67 | 1.642 | 95 | 12 |
| Pinned player with cheap-first pricing | 41 | 67 | 1.373 | 111 | 12 |
| V10 contingent pricing | 40 | 64 | 1.344 | 111 | 11 |

All three funded all 27 one-ore cases. In the two-ore cases, V10 gained zero and lost one completed city against both comparisons. In that position two different sellers held one ore each. One required a premium. The cheaper V10 deal acquired one ore, and the follow-up never funded the city. The result illustrates the cost of treating a low purchase price as a proxy for effective trading. A focused seller check separately holds the original trade and the seller's new city fixed while varying the proposer's financing. The candidate accepts when the proposer can still fund the city with the bank and declines when the alternative disappears. [Row-level results](price-probe.csv) · [Probe code](price_probe.py)

Reproduce from the repository root with the project Python environment.

```sh
PYTHONPATH=src PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python docs/experiments/v10-trade/price_probe.py > /tmp/v10-price-probe.csv
diff -u docs/experiments/v10-trade/price-probe.csv /tmp/v10-price-probe.csv
```
