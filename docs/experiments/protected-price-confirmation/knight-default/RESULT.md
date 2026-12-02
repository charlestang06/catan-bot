# Pricing with pre-roll Knight unblocking enabled

On eight fresh boards, protected pricing won 41 of 128 assignments and goal-directed offers won 40. The paired difference was **+0.78 percentage points**, with a 95% whole-board bootstrap interval of **−4.69 to +6.25**. Thirteen goal losses became wins and twelve wins became losses. The sample leaves the direction of the gameplay effect uncertain. This secondary sensitivity has no weight in the frozen 24-board promotion gate. [Frozen split and design](protocol.json) · [Paired results](summary.json)

| Opponents and response | Goal wins | Old priced wins | Protected wins | Protected minus goal, pp (95% interval) |
|---|---:|---:|---:|---:|
| Hard, incentive | 15/32 | 15/32 | 15/32 | 0.00 (−15.63, +15.63) |
| Hard, guarded | 9/32 | 12/32 | 12/32 | +9.38 (−6.25, +25.00) |
| Peer, incentive | 6/32 | 6/32 | 6/32 | 0.00 (−12.50, +12.50) |
| Peer, guarded | 10/32 | 8/32 | 8/32 | −6.25 (−15.63, 0.00) |

All 384 terminal assignments resolved. Each of eight board clusters retains all four seats and all four conditions in the 20,000 bootstrap resamples. Seven protected games withheld an otherwise sendable offer before a proven win. All seven won on that turn, as did their old-priced counterparts. Six executed the recorded proof exactly. In the seventh, the planner made the same bank trade and won by upgrading a different settlement. The other 121 priced/protected assignment pairs shared a trajectory after verifying identical offers at every focal proposal. Protected and old priced had identical wins on every assignment. [Full game journals](games.jsonl.gz)

The controlled witness still ended at ten on the Knight-enabled revision. The protected policy withheld the trade and built road 23 for Longest Road. When the old proposer offered brick and wheat for ore and the recipient accepted, the planner built city 52 and ended its turn at nine. [Witness branches](witness-result.json)

## Reproduction

The simulator used commit `643c42c99ee2bc2885aa296d0c74854dfbee14af` of this repository with the primary panel's frozen pricing patch and runner. The only differing hashed game source was `src/colonist_rl/planner/policy.py`, which enabled pre-roll Knight unblocking. The manifest also binds the distinct protocol and the full journal. [Source and engine identity](identity.json)

From the repository root, verify the archived outcomes and whole-board intervals with Python.

```sh
python docs/experiments/protected-price-confirmation/knight-default/analyze.py
```

To rerun play, activate the repository's pinned simulator environment and prepare a temporary snapshot.

```sh
study=docs/experiments/protected-price-confirmation
snapshot=$(mktemp -d)
git archive 643c42c99ee2bc2885aa296d0c74854dfbee14af src tools uv.lock | tar -x -C "$snapshot"
patch -s -d "$snapshot" -p1 < "$study/source-overlay.patch"
cp tools/protected_price_study.py "$snapshot/tools/"
mkdir -p "$snapshot/$study"
cp "$study/knight-default/protocol.json" "$snapshot/$study/protocol.json"
(cd "$snapshot" && PYTHONPATH=src python -m tools.protected_price_study panel --workers 3 --out raw)
```
