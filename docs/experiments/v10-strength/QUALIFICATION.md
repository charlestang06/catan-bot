# V10 release qualification

The sequential price ladder passed the prespecified release test. It won **335/768 (43.6%)**, compared with **254/768 (33.1%)** for pinned V9. It gained 158 wins and lost 77 on matched assignments. The pooled difference was **+10.55 percentage points** (95% stratified board-bootstrap interval +6.77 to +14.19, two-sided board sign-flip p = 1.59389e-07). [Machine-readable gate](qualification.json)

The 192 previously unused boards were divided equally among three opponent fields. Both policies played every physical seat on each board under the same 4,000-step limit and production multi-offer rules. The candidate, source, model assets, fields, seeds and decision rule were published before play. All 1,536 games finished. [Predeclared benchmark](https://github.com/charlestang06/colonist-rl/blob/e087139edbf6aa8e5f8be842e551afc3a741a778/docs/experiments/v10-strength/confirm-strength-freeze.json)

| Opponent field | V9 wins | V10 wins | Gained / lost | Difference, pp | 95% interval, pp |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three pinned V9s | 63/256 | 73/256 | 42 / 32 | +3.91 | -2.34 to +10.16 |
| Mixed-strength bots | 117/256 | 153/256 | 54 / 18 | +14.06 | +7.42 to +20.70 |
| Tournament-trained proxy and two V9s | 74/256 | 109/256 | 62 / 27 | +13.67 | +7.03 to +19.92 |

The promotion rule uses the pooled outcome. The field intervals describe transfer to those three simulated opponent populations. [All game records and timings](artifacts/confirm-strength/REPORT.md)

## Timing and trading

| Measure | Pinned V9 | V10 |
| --- | ---: | ---: |
| Median game p95 decision, ms | 75.94 | 83.24 |
| Median game p95 outgoing quote, ms | 27.11 | 37.75 |
| Cards paid per card acquired on outgoing deals | 1.295 | 0.853 |
| Settled outgoing offers per game | 8.582 | 10.331 |
| Net cards from outgoing deals per game | -2.691 | 2.224 |
| Final victory points per game | 7.680 | 8.207 |

The latency cap is twice V9’s value for each type of decision. Price and card intake describe how the policy plays. The held-out win comparison determines playing strength. [Trade counts and paired intervals](market-effects-confirm-strength.json)

## Reproduce the decision

From the release checkout and pinned Python environment, extract the recorded games and run the verifier against the original freeze commit.

```sh
study=docs/experiments/v10-strength
work=$(mktemp -d)
tar -xzf "$study/artifacts/confirm-strength/receipts.tar.gz" -C "$work"
PYTHONPATH=src .venv/bin/python "$study/qualification_receipt.py" confirm-strength "$work/records" "$work/cache" --freeze-commit e087139edbf6aa8e5f8be842e551afc3a741a778
```

The frozen verifier returns a NumPy boolean for its interval check. The receipt command calls that verifier and converts its check flags to standard JSON booleans for export. An independent calculation from the same 384 original four-game blocks reproduced all six gate decisions. [Independent receipt](independent-holdout.json) · [Independent verifier](independent_holdout.py)

Each of the three inputs under `inputs/confirm-strength/` can also be replayed with the shared research runner using the recorded Python hash seed and a shared cache. [Run a full panel](../../v9-research.md) · [Release implementation, native game and wheel](ladder/README.md) · [Test results](ladder/TESTS.md)

The release also integrates the two optional hand-forecast selectors added after the holdout began. The frozen holdout and the compatibility replay have separate source identities and receipts. [Final package verification](integration/README.md)
