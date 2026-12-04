# Repricing the six previously studied Army races

The frozen public-world estimator was scored on six historical positions, eight matched futures per position, with both legal purchases played to a native finish. Each forecast was generated on a clean export of stock v8. These positions informed the research question. The prospective panels measure generalization.

## When the card-first branch drew a Knight

These are the same 22 card-first draws previously used to check the four-turn Army model. A Brier score of zero is perfect. Each draw counts once in this comparison. The journal identifies its position and its paired tape.

| Event by four own turns | Prior forecast | Native forecast | Observed | Prior Brier | Native Brier |
|---|---:|---:|---:|---:|---:|
| Built a city | 58.8% | 31.8% | 27.3% | 0.302 | 0.255 |
| Acquired the exact site | 92.3% | 45.1% | 59.1% | 0.363 | 0.453 |
| New Army claim | 58.1% | 77.3% | 54.5% | 0.075 | 0.227 |
| Held Army | 79.3% | 93.2% | 77.3% | 0.072 | 0.125 |
| Focal seat won | 0.0% | 31.4% | 18.2% | 0.182 | 0.183 |
| A rival won | 14.9% | 0.0% | 18.2% | 0.041 | 0.182 |

The exact-site forecast moved closer to the observed average while losing accuracy by position. The model assigned zero recovery probability at vertices 36, 11, 26. The agent actually reached those sites in 6 of 10 Knight futures. Each forecast used only a handful of Knight worlds and restarted public planning memory. These data leave both explanations open.

## Blind purchases across all first faces

Each branch has 48 native finishes. The four-seat Brier score sums squared error over four winner probabilities. A uniform forecast scores 0.750 on every game. Winner accuracy splits credit across tied predicted winners. Repeated futures from one position share the same forecast. Six positions limit the strength of comparisons between models.

| Purchase | Focal win forecast | Focal wins | Highest visible rivals forecast / observed | Other rivals forecast / observed | Four-seat Brier | Winner accuracy |
|---|---:|---:|---:|---:|---:|---:|
| Buy a blind card | 47.8% | 22/48 | 35.4% / 37.5% | 16.9% / 16.7% | 0.572 | 52.1% |
| Build the exact settlement | 53.7% | 21/48 | 38.1% / 39.6% | 8.2% / 16.7% | 0.494 | 58.3% |

| Event by four own turns | Buy forecast / observed | Buy Brier | Settle forecast / observed | Settle Brier |
|---|---:|---:|---:|---:|
| Built a city | 33.8% / 29.2% | 0.206 | 57.1% / 58.3% | 0.219 |
| Acquired the exact site | 39.2% / 66.7% | 0.471 | 100.0% / 100.0% | 0.000 |
| New Army claim | 45.0% / 31.2% | 0.227 | 19.7% / 6.2% | 0.099 |
| Held Army | 57.5% / 47.9% | 0.196 | 36.4% / 22.9% | 0.099 |
| Focal seat won | 14.9% / 10.4% | 0.106 | 8.8% / 8.3% | 0.062 |
| A rival won | 8.4% / 16.7% | 0.148 | 17.9% / 20.8% | 0.107 |

## Choices at each public root

| Board and exact vertex | Prior Army | Native decision | Native card-minus-settle win estimate | Actual card / settle wins in 8 |
|---|---|---|---:|---:|
| 998614002, vertex 46 | Settle | Settle | -10.5 pp | 2 / 2 |
| 998614014, vertex 36 | Settle | Settle | +10.5 pp | 0 / 0 |
| 998614025, vertex 39 | Buy | Buy | +6.7 pp | 4 / 4 |
| 998614067, vertex 11 | Settle | Settle | -47.2 pp | 1 / 1 |
| 998614088, vertex 44 | Buy | Buy | +0.0 pp | 8 / 8 |
| 998614098, vertex 26 | Buy | Buy | +5.0 pp | 7 / 6 |

Across these six selected positions and their 48 paired futures, the new choice won 22, compared with 22 for the previous Army rule, 22 for the released waiting-cost rule, and 21 for stock v8. The new choice changed the previous Army recommendation on 0 of the six positions. Selecting these roots for a modeled Army race makes this a conditional comparison.

At vertex 39 on board 998614025, the public model estimated a +6.7-point win difference for buying and chose to buy. Its rule uses a 12.5-point decision threshold. The historical eight paired futures gave each purchase four wins. The earlier 32-future investigation recorded 24 card-first wins and 20 settlement-first wins. [Original follow-up](../../largest-army-race/depth/README.md)

| Vertex 39 event by four own turns | Buy forecast / observed | Settle forecast / observed |
|---|---:|---:|
| New Army claim | 40.0% / 62.5% | 13.3% / 12.5% |
| Built a city | 33.3% / 25.0% | 73.3% / 75.0% |
| Acquired the exact site | 86.7% / 75.0% | 100.0% / 100.0% |
| A rival won | 40.0% / 12.5% | 60.0% / 50.0% |

An independent rerun of vertex 39 reproduced the entire quote and took 9.9 process CPU seconds and 157.8 wall seconds. These clocks cover the eight public scenario pairs, including all 16 simulated finishes.

## Reproduction

Run the commands below from the repository root. Use a clean export of commit `262e7104` with this experiment folder copied into the same relative path, or a checkout with byte-identical tracked stock source. The quote command validates every tracked Python file in the simulator and tools against the commit and verifies the candidate lock. The score command verifies the prior archived inputs and reconstructs the entire table from the six forecasts and native action receipts.

```sh
PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python docs/experiments/army-purchase-continuations/archive/quote.py --stock-root /path/to/clean-export --workers 2
PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python docs/experiments/army-purchase-continuations/archive/timing.py --stock-root /path/to/clean-export
.venv/bin/python docs/experiments/army-purchase-continuations/archive/score.py --stock-root /path/to/clean-export
```

The unweighted per-root secondary scores give each position the same weight after first averaging over its Knight draws. The primary six-root Knight figures above reproduce the earlier draw-weighted observed frequencies. [Paired journal](scored-pairs.jsonl.gz) · [Complete scores](results.json) · [Source fingerprints](source.json)
