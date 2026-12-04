# Trading prospects at the second opening settlement

**Hypothesis.** Pricing a second settlement's exports can change the best opening pair. An ore-producing site may fund expansion through a deal with a rival who produces brick and lacks ore. The same pair of sites can have a different value at another table.

Both challengers shortlist the three highest legal sites from the frozen V9 opening network. They use the same 32 hypothetical dice sequences across every candidate and seat. At 8 and 16 table rolls, they measure the fraction of three purchases the focal hand could fund. The purchases are a road plus a settlement, a city, and a development card. Funding accounts for the starting grant, paired production and integer maritime prices. A 10-logit gap in the opening model requires a 10-percentage-point advantage in mean purchase access to overcome.

* `v10-opening-economy` uses the focal hand and its ports.
* `v10-opening` also considers one bilateral one-for-one deal. A rival can supply a card when it has more than its assumed recipe needs and wants the card we can spare. Each rival independently targets one of the same three recipes with equal probability. Across feasible exchange pairs, the model uses the offer with the highest chance of finding a partner. The focal hand must still fund any required maritime payments after the deal.

The limit to one exchange keeps the estimate cheap. Rival income uses public buildings already placed and guaranteed public card counts. The calculation holds this board fixed for each horizon and assumes cards accumulate. Remaining draft picks, interim spending, sevens, robber moves, seller threat incentives and actual bargaining enter only through subsequent gameplay. The production game uses normal V9 trading in both single-component arms. The decision changes only the second settlement. The incumbent picks every road, first settlement, and subsequent action.

## Opening audit

Run `PYTHONPATH=src python docs/experiments/v10-opening/audit.py` for the opening-only comparison on 24 development boards. Each board follows the incumbent through setup, so alternatives see identical positions. The audit counts changed actions, measures paired-site gross production, and estimates whether joint production, the grant and maritime exchanges alone could pay for a city after 16 rolls across 128 separate dice sequences. Mean incremental choice times are specific to this machine and load. The shared full-game study measures wins and interactive play under the production multi-offer rules.

| Second settlement policy | Changed from V9 / 96 | Mean gross pips | Solo city available after 16 rolls | Added time per second pick |
| --- | ---: | ---: | ---: | ---: |
| Pinned V9 | 0 | 19.92 | 42.57% | — |
| Own production and ports | 13 | 19.96 | 46.10% | 12.37 ms |
| Own production, ports and table | 10 | 19.99 | 43.59% | 13.86 ms |

The market model changed nine of the economy model's 96 choices. This establishes that modeled partner demand changes behavior even with a shared candidate list. The economy control increased projected solo city access by 3.53 percentage points against V9. The market model increased it by 1.02 points. The city calculation measures the unspent hand on hypothetical rolls and does not count sales or establish a win-rate improvement. [Opening audit output](audit.json)
