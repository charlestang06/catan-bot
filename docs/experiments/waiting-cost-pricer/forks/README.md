# Buying now or waiting on the same board

We dealt 96 new boards. **43** produced the qualifying decision. Each action received eight paired futures with matched deck, dice and steals, giving 344 pairs and 688 completed continuations. Both branches used ordinary v8 after the first purchase. The pricer saw the original player's observation and had no access to a future roll or draw. All win-rate intervals resample whole decision positions, keeping the eight futures together. [Frozen schedule](freeze.json) · [Protocol](PROTOCOL.md)

| Purchase at the decision | Focal wins in 344 futures |
| --- | ---: |
| Settle immediately, as stock v8 did | 128 |
| Always buy a card first | 130 |
| Use the earlier site-recovery rule | 131 |
| Use the waiting-cost pricer | 127 |

The pricer bought a card on two decisions. Across those 16 futures the card won six and the settlement won seven. Across all 43 positions the pricer's difference against stock was −0.29 percentage points (paired 95% interval −1.74 to +0.87). The difference against the previous site-recovery rule was −1.16 points (−6.40 to +4.07). [Results by decision and chosen action](summary.json)

Across all 344 settlement-first futures, the exact vertex generated 333 cards while its card-first counterpart waited. Mean forgone site production was **0.97** cards per decision, versus **1.02** estimated. The observable discounted port exchanges saved another **89 cards** in total. A card-first player reached the exact settlement by the second subsequent own turn in 242/344 futures (**70.3%**) against a mean price estimate of **68.1%**. The fork measurements validate the mean against a fresh sample. Recovery and payoff on a particular site still vary. [Counts and estimates for each position](summary.json)

Two examples show why those distinctions matter.

* On board **997781000**, the pricer favored buying the card **1.753 to 1.585** at vertex 28. It estimated the site would still be acquired in **97.4%** of futures and the actual player recovered it in **8/8**. Settling immediately still won **7/8** compared with **5/8** after buying. In the other card recommendation, vertex 50 on board 997781074, the card won one future and settling won none.
* On board **997781004**, the pricer preferred settling vertex 39 **1.500 to 1.117**. Its port contributed **0.125** projected points, and delay was expected to cost about **0.49 sheep and 0.15 brick**. Settling won **6/8** compared with **3/8** after buying. [Original player views, actual card faces and outcomes](games.jsonl.gz)

To measure the cost of delay, the settlement-first branch records economic receipts for that particular vertex. Production counts the site’s share of actual bank payments, including production on the roll before a post-roll recovery. The maritime measure counts resource cards saved on exchanges that were cheaper specifically because of this vertex. It excludes the purchase or terminal turn if trade order is ambiguous across branches. Both measures stop at the earlier of exact-site recovery, either game's end, or the end of the second subsequent own turn. The card branch records when the focal player actually acquired the site. [Collector and scorer](study.py)

Run from the repository root with the project environment.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
script=docs/experiments/waiting-cost-pricer/forks/study.py
.venv/bin/python "$script" score
.venv/bin/python "$script" replay
.venv/bin/python docs/experiments/waiting-cost-pricer/forks/verify_prices.py
.venv/bin/python -O docs/experiments/waiting-cost-pricer/forks/verify_prices.py
```

The replay regenerated both actions under all eight futures on the first eligible board and matched the full saved record. A portability correction made the first purchase debit execute under optimized Python. The two source locks had identical layouts, chance assignments and other gameplay sources. The forced continuations use stock v8 regardless of the quote. On every one of the 43 eligible decisions, every field of the shipped quote matched the original scorer in ordinary Python and matched the saved quote in optimized Python. `run --workers 3` regenerates all 96 boards with the final frozen schedule. [Initial source lock](pre-portability-freeze.json.gz) · [Per-position estimates and outcomes](summary.json) · [Public decision views and matched game records](games.jsonl.gz)
