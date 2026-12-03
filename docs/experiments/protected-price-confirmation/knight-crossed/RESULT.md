# Domestic pricing on the same 24 boards with pre-roll Knights enabled

With the Knight-enabled planner, finish-protected domestic pricing won **123 of 384** matched assignments and goal-directed trading won **105 of 384**. That is **+4.69 percentage points** (95% whole-board interval **+1.30 to +8.33**). Forty-six goal losses became wins, and 28 wins became losses.

The original planner gained 27 wins from protected pricing on these assignments, compared with 18 after enabling pre-roll Knight unblocking. The paired change in the pricing gain was **−2.34 points** (95% interval **−6.77 to +2.34**). The point estimate favors a smaller pricing advantage with Knights enabled, but the uncertainty spans zero. These observations reuse all 24 boards from the primary confirmation. The independent eight-board check remains a separate sample. [Frozen design](protocol.json) · [Original results](../summary.json) · [Eight-board sensitivity](../knight-default/RESULT.md)

| Opponents and response | Knight-enabled goal | Knight-enabled protected | Protected minus goal, pp (95% interval) | Change from original pricing gain, pp (95% interval) |
|---|---:|---:|---:|---:|
| Hard, incentive | 28/96 | 39/96 | +11.46 (+3.13, +19.79) | +1.04 (−8.33, +10.42) |
| Hard, guarded | 30/96 | 29/96 | −1.04 (−11.46, +9.38) | −5.21 (−16.67, +7.29) |
| Peer, incentive | 23/96 | 28/96 | +5.21 (−2.08, +12.50) | −1.04 (−13.54, +10.42) |
| Peer, guarded | 24/96 | 27/96 | +3.13 (−4.17, +10.42) | −4.17 (−11.46, +4.17) |
| Guarded responses combined | 54/192 | 56/192 | +1.04 (−5.21, +7.29) | −4.69 (−11.46, +2.08) |
| All conditions | 105/384 | 123/384 | +4.69 (+1.30, +8.33) | −2.34 (−6.77, +2.34) |

Old priced and protected pricing won the same 123 assignments. The guard withheld 23 offers across 23 games, and the protected player won on the vetoed turn in all 23. The old recipient accepted seven of those offers. For the other 361 assignment pairs, the runner independently checked the old proposal at each protected root and shared the trajectory after confirming complete proposal agreement. Every pair with a withheld offer received an independent old-priced rollout. The controlled witness with this exact Knight-enabled policy still reached ten after withholding the offer. [Per-arm and paired statistics](summary.json) · [Engine witness](../knight-default/witness-result.json)

All 1,152 Knight-enabled outcomes reached terminal winners. On each revision, all planners at the table used that revision's Knight rule. Across revisions, the first changed action in every divergent protected trajectory was a pre-roll Knight. The focal player made that change first in 121 assignments, an opponent made it first in 227, and 36 complete protected traces matched. Across-base comparisons therefore include both focal and opponent Knight play. [Full game journal](games.jsonl.gz)

## Integration into the public planner

The shipped `PlannerPolicy.propose(view)` and `act(view)` reproduced all 512 protected-policy games across the 24-board and independent eight-board Knight panels. Across 9,985 opportunities, the planner submitted the same 1,464 offers, including 636 two-card prices. All 38,014 ordinary focal actions and every winner matched. The replay kept the recorded opponent moves and used the simulator's original chance tapes. These checks establish that the integrated policy makes the measured decisions. [Replay verifier](../verify_planner_promotion.py)

The normal simulator CLI also finished four fresh games on board 611836200, rotating through the four seats. It submitted 18 focal offers and recorded 14 acceptances. Run the integration checks from the repository root.

```sh
PYTHONPATH=src:. uv run python docs/experiments/protected-price-confirmation/verify_planner_promotion.py
uv run colonist-rl simulate --candidate planner --planner-trades --games 4 --seed 611836200
```

## Verification and reproduction

For each board, seat and response/opponent cell, the analysis subtracts the original protected-minus-goal win difference from the Knight-enabled protected-minus-goal difference. Each of 20,000 bootstrap draws resamples 24 whole boards with all seats, cells, proposers and both revisions together. Both journals matched on board, seat, opponent order, chance seed and common dice prefixes. [Source hashes and archive identity](identity.json) · [Verification script](analyze.py)

From the repository root, verify both archived journals and recompute the estimates.

```sh
python docs/experiments/protected-price-confirmation/knight-crossed/analyze.py
```

To rerun gameplay, activate the pinned simulator environment and prepare the frozen source snapshot.

```sh
study=docs/experiments/protected-price-confirmation
snapshot=$(mktemp -d)
git archive 643c42c99ee2bc2885aa296d0c74854dfbee14af src tools uv.lock | tar -x -C "$snapshot"
patch -s -d "$snapshot" -p1 < "$study/source-overlay.patch"
cp tools/protected_price_study.py "$snapshot/tools/"
mkdir -p "$snapshot/$study"
cp "$study/knight-crossed/protocol.json" "$snapshot/$study/protocol.json"
(cd "$snapshot" && PYTHONPATH=src python -m tools.protected_price_study panel --workers 8 --out raw)
```
