# Opponent-specific price ladder

The personalized ladder won 27/60 games. The plain ladder won 28 and pinned V9 won 23. The paired change from the plain ladder was -1.67 percentage points (95% board-bootstrap interval -10.00 to +6.67).

The personalized and plain ladders played each of 15 development boards from all four seats. The third arm used pinned V9. A win gain or loss compares the two ladders on the same board and seat. The interval resamples boards within each field. The two-sided sign-flip test reverses all four seat differences on a board together.

| Field | Personalized wins | Plain ladder wins | V9 wins | Gained / lost | Difference, pp [95% CI] | Exact p | Unresolved, personalized / plain / V9 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| strong | 6/20 | 8/20 | 8/20 | 0 / 2 | -10.0 [-20.0, +0.0] | 0.5000 | 0 / 0 / 0 |
| mixed | 16/20 | 15/20 | 13/20 | 2 / 1 | +5.0 [-10.0, +20.0] | 1.0000 | 0 / 0 / 0 |
| human-style | 5/20 | 5/20 | 2/20 | 2 / 2 | +0.0 [-15.0, +15.0] | 1.0000 | 0 / 0 / 0 |
| pooled | 27/60 | 28/60 | 23/60 | 4 / 5 | -1.7 [-10.0, +6.7] | 1.0000 | 0 / 0 / 0 |

The secondary comparison pairs the personalized ladder with pinned V9 on the same boards and seats.

| Field | Gained / lost against V9 | Personalized minus V9, pp [95% CI] | Exact p | Unresolved pairs |
| --- | ---: | ---: | ---: | ---: |
| strong | 1 / 3 | -10.0 [-35.0, +10.0] | 0.7500 | 0 |
| mixed | 4 / 1 | +15.0 [-10.0, +35.0] | 0.5000 | 0 |
| human-style | 4 / 1 | +15.0 [+5.0, +25.0] | 0.2500 | 0 |
| pooled | 9 / 5 | +6.7 [-5.0, +16.7] | 0.4648 | 0 |

| Field | Personalized action / offer p95, ms | Plain ladder action / offer p95, ms | V9 action / offer p95, ms |
| --- | ---: | ---: | ---: |
| strong | 89.80 / 31.48 | 83.38 / 37.13 | 76.96 / 29.24 |
| mixed | 77.17 / 40.33 | 82.06 / 41.80 | 59.77 / 24.06 |
| human-style | 81.99 / 37.36 | 70.08 / 31.64 | 77.36 / 25.78 |
| pooled | 82.26 / 35.25 | 73.91 / 36.57 | 73.38 / 26.77 |

Latency is the median of each game's focal p95. The personalized planner prices the original and adjusted invitation from the same purchase scores to record disagreements in the timed call.

## Changes to bargaining

| Field | Reached offer opportunities | Changed | Changed terms | Changed audience | Reordered shared recipients | Added / withheld | Games with a first change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| strong | 721 | 136 (18.9%) | 51 | 47 | 15 | 1 / 61 | 20 |
| mixed | 866 | 223 (25.8%) | 111 | 97 | 23 | 1 / 70 | 20 |
| human-style | 783 | 145 (18.5%) | 47 | 43 | 14 | 3 / 65 | 20 |
| pooled | 2370 | 504 (21.3%) | 209 | 187 | 52 | 5 / 196 | 60 |

| Pooled outgoing trades | Invitations | Settlements | Cards paid | Cards acquired | Paid per acquired |
| --- | ---: | ---: | ---: | ---: | ---: |
| Personalized | 2174 | 610 | 770 | 889 | 0.866 |
| Plain ladder | 2312 | 592 | 743 | 860 | 0.864 |
| Pinned V9 | 1670 | 534 | 731 | 572 | 1.278 |

The learner observed 610 settlements and 2406 explicit refusals. Its neutral shadow compared all 3141 quote calls on the personalized player's actual observations and turn histories. The table counts a reached offer opportunity whenever either policy proposed an invitation. Changes to terms, audience and order can overlap.

The first differing invitation in each game occurred on a shared history. After those divergences the personalized player reached 1786 further offer opportunities. The neutral shadow disagreed on 444 of them. On a turn whose earlier offer had changed, it reached 440 later offer opportunities. These subsequent comparisons use the observed personalized history. The paired terminal results include the consequences of both policies' choices across their separate trajectories.

Original manifests, result packets and four-seat cache blocks are in the [receipt archive](receipts.tar.gz), SHA-256 `e25aa87c172ea0e671bd8e0846b5dbb5a8addf2aac2418925998656cabea7043`. [Frozen source, selectors, seeds and analysis](protocol.json) · [Numeric results](summary.json)
