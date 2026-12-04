# Adding stratified purchase search and competing sellers to the price ladder

The combined player won 37/72 games, the standalone ladder won 35/72 and pinned V9 won 32/72. Each player occupied all four focal seats on six fresh boards in each field. The full-game runner used the multi-offer market throughout. [Complete three-arm results](artifacts/combined-ladder/REPORT.md) · [Checksummed game records](artifacts/combined-ladder/receipts.tar.gz)

The paired comparisons below use the standalone ladder as the baseline. A gain is a board and seat where the combined player won and the standalone ladder lost. The confidence intervals resample four-seat boards within each field. The two-sided sign-flip test also uses board-level differences. These exploratory comparisons use the development assignments frozen with PRNG seed 294187532. [Analysis source](analyze.py)

| Field | Wins gained | Wins lost | Difference, pp | Paired 95% interval, pp | Sign-flip p |
| --- | ---: | ---: | ---: | ---: | ---: |
| Strong | 2 | 3 | -4.2 | [-16.7, +8.3] | 1.0000 |
| Mixed | 3 | 1 | +8.3 | [-8.3, +29.2] | 0.7500 |
| Human-style | 3 | 2 | +4.2 | [-8.3, +16.7] | 1.0000 |
| All fields | 8 | 6 | +2.8 | [-5.6, +12.5] | 0.7812 |

To recompute this contrast, extract the receipt archive. Load each field with `panel(records / field, cache)` from `analyze.py`, then call `paired([(p['ladder'], p['combo']) for p in panels])` with the strong, mixed and human-style panels in that order.
