# When one card is enough

With three submissions available, the new pricer chose a cheaper offer on one development board and kept the premium on the other. The replay uses the original turn owner's hand and the original opponents' decision policies.

| Board and turn | Original price | New price and response |
| --- | --- | --- |
| 497620000, turn 30 | Seat 3 accepted wheat and ore for brick. | Seat 2 accepted ore alone. The buyer kept its wheat and could still build a road. With just one submission left, the buyer offered wheat and ore immediately. |
| 497620001, turn 46 | Seat 1 accepted wood and brick for wheat, funding a city. | The buyer immediately offered the same two cards. Seat 1 accepted. When separately asked about each legal one-card payment, seat 1 refused all four. |

Each price comparison starts on a copy of the original board, market and player memories. The candidate can continue after a refusal under the original settlement rule. Both of its actual opening offers in these examples settled immediately. The runner also verifies that both uninterrupted control games reproduce the archived action traces and outcomes. The full panel measures the change in win rate. [Position receipts](receipt.json) · [Study protocol](../PROTOCOL.md)

To reproduce the receipts, prepare the runtime and three pricing modules using the study's setup instructions. From the repository root, run the following command with that runtime. [Runtime setup](../REPRODUCE.md)

```sh
study=docs/experiments/negotiated-pricing
run=runs/reproduce-negotiated-pricing
PYTHONPATH="$run/v9/src" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 \
  OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python \
  "$study/positions/replay.py" --overlay "$run/overlay" --output "$run/positions.json"
cmp "$run/positions.json" "$study/positions/receipt.json"
```
