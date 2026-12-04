# Cost of an Army-race purchase quote

Computing the four-turn Army race added **30.4 ms of process CPU** per eligible race (paired median over 10 positions, paired 95th percentile 34.8 ms). The complete race quote took 54.7 ms median CPU against 26.4 ms for the released quote. On the other 21 positions the challenger delegated to the released price, with a median paired cost of 0.25 ms. The full calculation arises at most once per game.

| Public decision | Positions / paired calls | Released CPU median | Challenger CPU median | Paired extra CPU median / P95 | Released / challenger wall median |
| --- | ---: | ---: | ---: | ---: | ---: |
| Race evaluated | 10 / 40 | 26.4 ms | 54.7 ms | +30.4 / +34.8 ms | 228 / 454 ms |
| Released quote retained without a race | 21 / 84 | 19.4 ms | 19.9 ms | +0.25 / +2.45 ms | 172 / 187 ms |
| All archived positions | 31 / 124 | 24.1 ms | 32.1 ms | +1.03 / +33.1 ms | 198 / 277 ms |

The host was also running several simulations. Median wall time approached half a second for evaluated races, while the process used about 55 ms of CPU. The paired CPU overhead is calculated on matched calls within each board, so it can differ from subtracting the two reported marginal medians. [Paired timings and source identities](results.json)

The benchmark uses every one of the 31 previously replayed public purchase positions. They were selected in an earlier study that included all seven purchases recommended by its waiting-cost pricer and 24 sampled settlement recommendations. That deliberate selection makes the raced versus ordinary cases useful for timing. Fresh full games provide the estimate of how often either occurs in normal play. [Position selection](../../waiting-cost-pricer/extended/positions/README.md) · [Fresh full games](../arena/README.md)

Both timed functions receive the same already-decoded observation and exact settlement vertex. Every candidate call computes the released waiting-cost quote itself before any race calculation. Each arm runs once on each position for warm-up. Four subsequent passes shuffle the position order with a fixed seed and alternate which arm runs first. Each board therefore contributes two pairs in each ordering. The per-board paired overhead is the median of its four candidate-minus-released times. The summary gives the median and interpolated 95th percentile across those board values. The same aggregation applies to absolute timings. Source hashes, every observation identifier, case quotes, all 124 timing pairs and both clocks are archived. The benchmark covers public pricing alone and excludes decoding the snapshot, selecting a settlement with stock v8 and simulated game execution. [Measurements](results.json) · [Benchmark](bench.py)

Run from the repository root with the locked project environment.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
.venv/bin/python docs/experiments/largest-army-race/latency/bench.py time
.venv/bin/python docs/experiments/largest-army-race/latency/bench.py verify
```

## What the forecast says on two previously replayed boards

The two boards below were named in the earlier study before testing this challenger. The forecast rows condition on the next focal purchase being a Knight. The eventual win counts come from the earlier 16 continuations per move and include every card face. Both first purchases legally compete for resources at the decision.

| Board and position | Conditional plan | New Army claim by four own turns | Holds Army at four | First city by four | Named site by four | Rival finishes by four |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 997786082, vertex 32 | Buy now, recover site | 50.0% | 46.9% | 84.4% | 100% | 12.5% |
| | Settle, buy later | 31.3% | 31.3% | 81.3% | 100% | 15.6% |
| | Settle, save for city | 0% | 0% | 100% | 100% | 18.8% |
| 997786259, vertex 9 | Buy now, recover site | 100% | 100% | 21.9% | 75.0% | 0% |
| | Settle, buy later | 90.6% | 90.6% | 25.0% | 100% | 0% |
| | Settle, save for city | 0% | 0% | 84.4% | 100% | 0% |

**Vertex 32.** On turn 63, the focal player had four points, two played Knights and an empty development hand. A rival had also played two Knights and held one face-down development card. The challenger projected a 44.4% chance of a Knight draw. If that Knight was purchased first, it expected a four-turn competitive edge of 0.331 points over settling and buying later. The corresponding old conditional advantage was 0.438. After weighting all possible card faces, the blind-buy margin fell from 0.075 to 0.027, below the 0.03125 buy threshold. The recorded card-first continuations included one win out of 16 and settling won zero. [Board and observed winning sequence](../../waiting-cost-pricer/extended/horizon/README.md)

**Vertex 9.** On turn 19, the focal player had played one Knight and held another. No rival had played a Knight. The forecast put the blind draw's Knight probability at 54.5%. Buying it immediately was projected to claim Army in every world, but settling first and buying later still claimed in 29/32 worlds. The immediate purchase regained the site in 24/32. Settling and saving offered the quickest route to the first city. The four-turn competitive edge over the better settlement follow-up was 0.269 against the old conditional estimate of 0.354. The blind-buy margin fell from 0.065 to 0.018, again preserving the immediate settlement. On the recorded continuations settling won 10/16 against 9/16 for buying. [Paired outcomes and moves](../../waiting-cost-pricer/extended/positions/README.md)
