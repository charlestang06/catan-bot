# Complete-game rollout observation reuse

This isolated engineering change reuses the `Observation` returned by
`FourPlayerGame.step` as the next policy input in the second-settlement
counterfactual runner. Previously the loop called `game.observe()` again after
every step. Each duplicate call rebuilt the legal menu and reconciled public
resource beliefs. The simulator's own `step` still performs its normal legality
read and returns its normal post-step view; action rules and decision code are
unchanged.

The probe used only excluded synthetic logical board 7, focal seat 3, one
`TRAIN_FEASIBILITY`-domain world/chance pair, and its five frozen settlement
roots. A `cProfile` sample of the first root recorded 804 `observe` calls for
268 steps and 0.496 seconds cumulative inside `observe`, out of 1.012 seconds
total profiled function time. The regression test first failed at 804 calls
against a `2 × steps + 1` upper bound, then passed after reuse.

| Root index | Before CPU seconds | After CPU seconds | Winner / steps |
| --- | ---: | ---: | --- |
| 13 | 0.462113 | 0.318022 | 1 / 268 |
| 23 | 0.490843 | 0.369970 | 2 / 282 |
| 37 | 1.036918 | 0.704704 | 1 / 363 |
| 24 | 1.405571 | 0.798626 | 0 / 408 |
| 2 | 1.271852 | 0.799809 | 3 / 354 |
| **Total** | **4.667297** | **2.991131** | **All five full terminal tuples identical** |

The sampled continuation CPU time fell 35.9%, or 1.56× throughput. This is a
single excluded-world engineering measurement, not a population or full-role
runtime estimate. It does not change the already running frozen 6,400-game
TRAIN_FIT role, whose source checkout remains untouched. Future real-state
counterfactual collectors can follow the same post-step-view pattern.

An independent excluded seed-7 complete game checked
`StepResult.observation == game.observe()` after **all 401 steps**. It included
both setup phases, 103 dice rolls, 31 robber moves, 23 bank trades, 25
development-card purchases, 20 played development cards, and 102 end turns.
An additional excluded seed-7/seat-0 paired root had the same full terminal
tuple in the unchanged and optimized checkouts: root index 0, winner 2,
271 steps, focal 7 VP and strongest opponent 10 VP. Its single-case process
times (0.442 versus 0.502 seconds) were noisy, so the 1.56× figure remains a
five-root local measurement rather than an asserted general speedup.
