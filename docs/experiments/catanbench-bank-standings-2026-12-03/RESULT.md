# Bank spending on 64 matched boards

All 192 games reached a winner. Each arm played each actual starting seat 16 times against AlphaBeta, ValueFunction and Weighted Random. See [the evaluation design](PROTOCOL.md).

| Policy | Wins | Capped VP | Mean place | VP share | Second | Third | Fourth |
|---|---:|---:|---:|---:|---:|---:|---:|
| Current v6 | 39/64 | 8.797 | 1.516 | 37.26% | 27.34% | 10.94% | 0.78% |
| Forced 4:1 | 39/64 | 8.812 | 1.516 | 37.22% | 27.34% | 10.94% | 0.78% |
| Selective bank/port | 39/64 | 8.797 | 1.516 | 37.19% | 27.34% | 10.94% | 0.78% |

## Matched comparisons

Entries give the mean change followed by a whole-board 95% bootstrap interval. Lower place is better. Percentage-point differences are labeled pp. Intervals are per metric, without multiple-comparison adjustment. A zero-width empirical interval arises when all observed differences are zero. Sampling a wider board population can still yield differences.

### Forced 4:1 versus Current v6

Won 0 assignments the reference lost and lost 0 assignments the reference won. Both lost on 25 boards. On those boards the challenger placed higher 0 times and lower 0 times.

| Metric | All boards | Both lost |
|---|---:|---:|
| Win rate (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Capped VP | +0.016 [-0.047, +0.094] | +0.040 [-0.111, +0.240] |
| Mean place | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Table VP share (pp) | -0.037 [-0.237, +0.172] | +0.003 [-0.302, +0.314] |
| Second-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Third-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Fourth-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |

### Selective bank/port versus Current v6

Won 0 assignments the reference lost and lost 0 assignments the reference won. Both lost on 25 boards. On those boards the challenger placed higher 0 times and lower 0 times.

| Metric | All boards | Both lost |
|---|---:|---:|
| Win rate (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Capped VP | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Mean place | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Table VP share (pp) | -0.062 [-0.235, +0.050] | +0.000 [+0.000, +0.000] |
| Second-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Third-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Fourth-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |

### Selective bank/port versus Forced 4:1

Won 0 assignments the reference lost and lost 0 assignments the reference won. Both lost on 25 boards. On those boards the challenger placed higher 0 times and lower 0 times.

| Metric | All boards | Both lost |
|---|---:|---:|
| Win rate (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Capped VP | -0.016 [-0.094, +0.047] | -0.040 [-0.240, +0.111] |
| Mean place | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Table VP share (pp) | -0.025 [-0.298, +0.215] | -0.003 [-0.314, +0.302] |
| Second-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Third-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |
| Fourth-place credit (pp) | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] |

[Four-seat score journal](scores.jsonl) · [Machine-readable statistics](summary.json) · [Scoring script](score.py)

Enable either experimental policy with `--candidate planner --bank-settlement selective` or `--bank-settlement forced` in simulate or evaluate. Python callers can use `PlannerPolicy(bank_settlement="selective")`. The default is `off`. Runtime checks revalidate the target before building and give proven winning moves priority. The scores above come from the experimental harness.
