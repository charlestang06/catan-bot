# Contested settlements against the hybrid lineup

The harder lineup produced more post-setup settlement races and more legal
decisions where the two rules disagreed. The public forecast predicted
denial better than the legal-reach control. The original matched futures
showed no gameplay improvement from following it.

The rerun used the newly qualified hybrid table of heuristic,
ore–wheat–sheep, and port opponents. The pinned simulator, 24 boards, four
focal seats, chance seeds, settlement filter, intervention threshold, and
shared immediate-point and win logic were held fixed from the mixed
experiment. Both panels start after ordinary snake setup.
[Opponent qualification](../../opening-opponent-pool-2026-12-02/RESULT.md) ·
[Original protocol](../PROTOCOL.md)

| Measure | Mixed | Hybrid |
| --- | ---: | ---: |
| Games | 96 | 96 |
| Decisions with a valuable geometric contest | 860/4,405 (19.5%) | 1,251/4,353 (28.7%) |
| Decisions with existing connections for both sides | 271 (6.2%) | 486 (11.2%) |
| Focal passes with a contest | 440/2,170 (20.3%) | 642/2,154 (29.8%) |
| Nominated sites denied before the next focal turn | 27/440 (6.1%) | 38/642 (5.9%) |
| Exact claims / adjacent blocks at nominated sites | 24 / 3 | 28 / 10 |
| Legal equal-point intervention opportunities | 1 | 6 |
| Disagreements | 1 | 6 |

Across all geometric site-windows on the hybrid table, rivals denied
57 of 955 sites, including 35 exact claims. The hybrid produced more
contested positions. The chance of a denial conditional on a contested
pass stayed near 6%.

## Calibration

The forecast averaged 7.4% risk against 5.9% observed. The control
averaged 22.9%. The site Brier score was **0.0508 forecast versus 0.0878
control**, with a forecast-minus-control difference of −0.0370 and a
descriptive whole-board bootstrap interval of [−0.0473, −0.0234].
A constant-rate benchmark estimated from the other boards scored 0.0558.
Per-rival Brier scores were 0.0168 forecast and 0.0269 control.

The forecast missed eight denials among 497 zero-risk predictions.
In the 27 windows forecast at 60% or higher, predictions averaged
83.0% against 48.1% observed. The improved average score therefore
coexisted with substantial overconfidence in the highest-risk bin.
[Calibration bins and case results](summary.json)

## Original matched outcomes

Six disagreements came from five reference games on five boards. The
control won four branches and the forecast won three. One pair favored
the control and five had identical focal win status. No rival denied a
site targeted by the control in either branch of any original replay.

The only win difference was board 202612028, seat 1, turn 43. The
control took contested vertex 10 and won with 11 points. The forecast
assigned zero risk to vertices 10 and 11 and chose legal vertex 3
instead, finishing with seven points. The rival never denied either
contested vertex during the forecast branch's response window. This
case changes which settlement the focal player builds and the eventual
winner, with no observed near-term rival denial.

## Alternate matched futures

Across each original future and eight alternate dice and steal seeds per
position, the control won 36 of 54 branches and the forecast won 32.
Six pairs favored the control, two favored the forecast, and 46 agreed.
These repetitions probe sensitivity at six positions. Two positions
come from the same game, and each set of nine keeps the snapshot deck fixed.

One alternate future produced a real denial. On board 202612041, seat 1,
turn 67, the forecast put zero risk on vertex 3 and built at vertex 13.
Seat 3 then claimed vertex 3 before seat 1 returned. The control had
secured it at the root. Seat 1 won both branches. Across all 54 pairs,
this was the only near-term rival denial of a site targeted by the control.

## Reproduction

Use the source extraction and invocation in the [original protocol](../PROTOCOL.md).
The hybrid runner is derived from the original with this one substitution
before running the screen and sensitivity replay:

```sh
sed 's/^TABLE = "mixed"$/TABLE = "hybrid"/' "$study/study.py" \
  > "$source_dir/tools/settlement_study.py"
```

The source revision remains `50ee89dd5f5f89e4fa4ce72a6ffddd2e2e7cdf9d` and
the corrected engine remains `ecf931181b9a65bb4116a2153fb78c16f1438e00`.
Board seeds are 202612020–202612043 and chance domain is 221602.

[Case archive with manifests and all 54 matched futures](case-data.tar.gz)
