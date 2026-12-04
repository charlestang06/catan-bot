# Who reaches an open destination first?

A public forecast assigns probability to each of the four players settling at the nominated intersection, each player settling next to it, and the destination staying available. An adjacent settlement removes the target from play under the distance rule. The focal player's own choice to settle adjacent is a separate outcome. The eight-turn window includes the present post-roll turn and the seven that follow it. A game that finishes with the destination still open stays in that category. [Enrollment and comparison rules](PROTOCOL.md) · [Frozen forecast](race.py)

## Held-out forecast performance

There were **278 different board/site projects on 64 held-out boards**, following 148 development projects on 32 other boards. The target owner settled exactly there 40 times and closed their own destination by settling next to it seven times. Thus a rival preempted the target in 20/278 projects. [Raw public snapshots and eventual first occupants](holdout.jsonl.gz) · [Forecasts matched to the actual root actions](holdout-predictions.jsonl.gz)

| Held-out metric, lower is better | Development class frequencies | Development distances | Public competing forecast | Fitted 5% mixture with class frequencies |
| --- | ---: | ---: | ---: | ---: |
| Nine-class Brier | 0.4061 | 0.3503 | **0.2590** | 0.2603 |
| Nine-class log loss | 0.9197 | 0.8093 | **0.4441** | 0.4524 |
| Rival first, Brier | 0.0668 | 0.0616 | **0.0404** | 0.0410 |
| Owner at exact site, Brier | 0.1237 | 0.0967 | **0.0792** | 0.0798 |
| Any closure by four table turns, Brier | 0.0935 | 0.0850 | **0.0468** | 0.0479 |
| Any closure by eight table turns, Brier | 0.1852 | 0.1564 | 0.1239 | **0.1237** |

The distance control learned frequencies for the owner's remaining roads crossed with the nearest rival route to the destination or its neighbors. It shrank sparse cells toward the development frequency. Playable policy comparisons are in the parent report. [Metrics, intervals and reliability](summary.json) · [Development calibration](calibration.json)

Relative to the distance control, the paired nine-class Brier difference was −0.0914 (95% whole-board interval −0.1344 to −0.0488), and the rival-first Brier difference was −0.0213 (−0.0349 to −0.0098). The four- and eight-turn closure differences were −0.0383 (−0.0530 to −0.0247) and −0.0325 (−0.0546 to −0.0108). Twenty-nine of 278 projects closed during the first four turns and 67 within eight. Of the 211 open at the deadline, 145 were later occupied or closed, and nine had already ended with an open site before the full window expired. [Paired board-level uncertainty and timing](summary.json)

The structural forecast ranked the correct seat first on 64/67 closures and identified the correct rival seat on all 20 rival-first outcomes when comparing only the three opponents. Rival-first AUC was 0.957. All observed events received some positive raw probability. [Predictions, calibration bins and tournament-field breakdowns](summary.json)

On the 32 held-out projects where stock actually purchased the first road along the chosen route and the existing v7 own-arrival estimator was in scope, 13 sites had been claimed by their owner through the second later own turn. Four of those acquisitions occurred on offset eight, beyond this study’s eight-table-turn window. But adding remembered status to the training-only distance lookup produced a nine-class Brier of 0.3507 versus 0.3503 (paired difference +0.0003, 95% interval −0.0101 to +0.0107). Remembered targets began closer. [Supported paid-road subset](summary.json) · [Memory experiment](memory.json)

## Earlier results and scope

The earlier contested-settlement experiment followed 440 passes with a reachable rival. In 27 cases a rival denied the nominated site before the focal player got another turn. That short-horizon public forecast had Brier error 0.0423 against 0.0862 for legal reach and 0.0578 for the leave-one-board-out rate. A separate v7 estimator predicts the owner's arrival at the exact site after a paid road. Its two-own-turn Brier score was 0.2242 across 238 held-out nominations. These studies informed the comparison here. The present forecast names every possible claimant and neighboring block from an earlier spending menu. [Earlier rival-denial results](../../contested-settlements-2026-12-02/RESULT.md) · [Earlier own-site arrival results](../../v7-improvements/roads/RESULT.md)

V8 supplied the focal policy in fresh, seat-balanced peer and mixed games. Of the candidates within two unpaid roads, a snapshot enrolled the current remembered site or the high-value site selected from pips, port, and road cost. Intervals resample boards within field and focal seat. [Frozen assignments](assignments.json) · [Separate game histories](holdout-actions.jsonl.gz)

The model tests each player’s publicly possible hand and ports on 24 common dice paths. Each legal destination competes against other reachable purchases. Shortest road distance, site production and useful ports determine which payable sites are attractive. Seat order determines which claimant gets the first chance. The model stops its accounting for the nominated site when any of the four players first occupies it or an open neighbor. It approximates future purchases and does not explicitly simulate domestic trades, discards, later robber moves, new buildings away from the targeted neighborhood or game-ending card draws. [Forecast and assumptions](race.py)

## Individual intersections

Eight held-out sites were closed by a rival neighbor across eight distinct boards. The forecast's top-ranked (rival, neighboring vertex) identified all eight, including six positions with two or more available neighbors. Choosing the closest rival and neighbor by road distance also identified all eight. This is accuracy conditional on a rival neighbor actually closing the site. It says little by itself about when to treat the threat as urgent. [Individual forecasts and actual blocking intersections](blockers.json)

For example, on board 811371030 on turn 69, the model ranked seat 0 and vertex 41 as the likeliest rival and neighbor to close site 42. It gave that specific block just 2.7%, and any rival closing site 42 only 3.6%. Seat 0 settled at 41 five table turns later. [Forecast probabilities](blockers.json)

## Reproduction

Run the commands below in the pinned gameplay checkout described in the parent report. The captures and the independent action streams can be regenerated concurrently in separate processes; both scoring steps consume the completed native streams. The primary probabilities, development calibrator, raw journals and model comparison have content hashes. [Analysis registration](analysis-lock.json) · [Evidence hashes](evidence.json)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
lane=docs/experiments/v8-destination-race/forecast
for stage in development holdout; do
  python "$lane/capture.py" check --stage "$stage"
  python "$lane/actions.py" check --stage "$stage"
  python "$lane/predictions.py" check --stage "$stage"
done
python "$lane/score.py" check
python "$lane/memory.py" check
python "$lane/blockers.py" check
```

Use `run` in place of `check` to regenerate. Each capture's `replay` mode independently plays the first peer and mixed assignment again.
