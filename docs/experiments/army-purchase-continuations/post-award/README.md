# Buying the next point after taking Largest Army

Of 96 fresh boards, the focal player first acquired Army on 11. Eight offered both building plans on the claim turn, and three offered no qualifying menu within the window. Seven qualifying cases were first awards and one was a takeover. Each of these eight positions supplied 12 matched futures. All eight public positions could be reconstructed and the six-world chooser kept stock at each one. [All screened boards](screen.jsonl.gz) · [Native results](summary.json)

| Policy after the award | Focal wins, 96 futures | Named city by four own turns | Named site by four | Held Army at finish |
| --- | ---: | ---: | ---: | ---: |
| Stock spending | 40 | 22 | 56 | 83 |
| Pursue named city | 42 | 39 | 54 | 83 |
| Pursue named settlement | 42 | 23 | 57 | 83 |
| Public six-world chooser | 40 | 22 | 56 | 83 |

City priority gained eight stock losses and gave back six stock wins. Its +2.08-point win difference had a 95% interval from **−5.21 to +10.42** points across the eight boards. Site priority gained 12 and lost 10, with a board interval of **−3.13 to +7.29** points. Holding those eight positions fixed and resampling their paired futures instead gave intervals of −5.21 to +9.38 for city and −7.29 to +11.46 for site. The smaller and uncertain win effect is the quantity relevant to play. [Board and chance intervals](summary.json)

For stock, the six-world estimates predicted 56% focal wins on average and observed 42%. For city priority they predicted 52% and observed 44%, and for site priority 42% against 44%. The four-seat Brier scores were 0.583, 0.479 and 0.500 respectively (lower is better, uniform is 0.750). The policy still needed to rank small *differences between plans* at each position to benefit. [Forecasts and paired winner switches](forecasts.json)

## The decisions at the table

The first branch plays stock v8. The city branch picks the player's highest-production upgradeable settlement. The settlement branch uses v8's remembered vertex if reachable, otherwise a connected high-production vertex or a vertex one road away. These two branches can direct an affordable port trade or save toward the target through the next two own turns. They leave certified finishes, development plays, robber decisions and domestic trade responses to v8. The named targets, actual purchases, eventual scores and winning seat are retained for every branch. [Spending policy](plans.py) · [Registered intervention](PROTOCOL.md)

The fourth decision rule is a chooser. At the same spending menu, it samples six worlds using the acting player's information. Inside each world it tries each of the three plans, with native v8 opponents, through the first ten-point finish. It chooses a named plan only if the plan wins at least two more sampled games than stock. It then takes that plan's actual branch on the untouched evaluation state. Each evaluation triple uses common dice, steals and remaining deck across the three plans. The public planning worlds and evaluation futures have separate seeds and hidden hands. [Decision rule](SELECTION.md) · [Native continuation runner](forks.py) · [Public world construction](../METHOD.md)

For fresh positions, the screen selects at most one root per board. A legal spending menu with a reachable settlement site and an existing city-upgrade candidate must occur on the claim turn or the following own turn. The primary comparison gives each board equal weight, and the board interval resamples whole positions. The fixed-position interval instead resamples only matched futures at each observed board. [Schedule](schedule.json) · [All screened public positions](screen.jsonl.gz) · [Selected boards](selection.json)

## The fresh takeover

On mixed board **998735011**, seat 1 took Army from seat 0 on turn 87. Before the Knight the public scores were **7, 5, 5, 5**. Only then did the first menu with both named plans appear. Every branch already includes the city stock bought immediately after the takeover. [Captured public position and event order](screen.jsonl.gz) · [Matched winners](native.jsonl.gz)

## Historical vertex 39

On the original chance sequence, seat 0 plays its fourth Knight on turn 66 and takes Army from seat 2, the seven-point rival. It then settles vertex 39 on the same turn. The 24 new futures from this known menu have their own result. [Original matched example](../../largest-army-race/depth/README.md) · [Paired evaluation futures](native.jsonl.gz)

From that post-settlement menu, stock won **16/24**, prioritizing the upgrade of 39 won **16/24**, and pursuing site 37 won **18/24**. The six planning worlds produced four stock wins, three city wins and five expansion wins, so the chooser kept stock under its two-win threshold. The original city finish at 39 was real, but repeating that exact route was only one way to win from the menu. [Four-seat forecasts](forecasts.json) · [Paired moves and winners](native.jsonl.gz)

## Linking both purchases to the next named build

On fresh peer board **998733036**, seat 2 could buy a card or settle vertex 14 on turn 48. Seat 3 held Army and was tied on six visible points with seat 1. Seat 2 had four points and three played Knights. Both stock follow-throughs below reproduce the ordinary two-branch position test. Each row contains the same 12 evaluation futures. [Public case selection and geometry](CROSSED.md) · [All purchase sequences and scores](crossed.jsonl.gz)

| First purchase and next priority | Seat 0 wins | Seat 1 wins | Seat 2 wins, focal | Seat 3 wins, incumbent | Army takeovers by seat 2 by four |
| --- | ---: | ---: | ---: | ---: | ---: |
| Card, normal v8 | 6 | 3 | **3** | 0 | 7 |
| Card, city at 19 | 5 | 6 | **0** | 1 | 4 |
| Card, settle 14 | 5 | 4 | **2** | 1 | 6 |
| Settle 14, normal v8 | 4 | 6 | **0** | 2 | 2 |
| Settle 14, upgrade 14 | 4 | 5 | **1** | 2 | 1 |
| Settle 14, next site unavailable, play v8 | 4 | 6 | **0** | 2 | 2 |

With normal follow-through, buying produced seven takeovers within four own turns. The focal agent won two of those seven. The twelve futures are one board with the original hidden state fixed. [Native outcomes for all six routes](crossed-summary.json)

## Another earlier stock-arena takeover

As a separate check after the fresh screen yielded only one transferable award with competing plans, we used every board in the previous 128-board stock arena on which the focal player's first Army acquisition displaced another player. Three boards qualified. The public chooser favored the settlement and matched stock's wins. [Selection and complete results](archived-transfer-summary.json) · [Replayed purchases](archived-transfer-native.jsonl.gz)

## Reproduction

With the stock runtime at revision `262e7104923665f471d9c90c81bacb340b47218d` and the experiment directory present, run the following at the repository root.

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
dir=docs/experiments/army-purchase-continuations/post-award
.venv/bin/python "$dir/roots.py" check
.venv/bin/python "$dir/forks.py" verify
.venv/bin/python "$dir/forecasts.py" verify
```

To regenerate the journals from the frozen schedules, run `roots.py run`, `forks.py native`, `forks.py public`, `forks.py score` and `forecasts.py write` in that order. The two fork collection commands can run concurrently. [Source lock](fork-lock.json) · [Native outcomes](summary.json) · [Four-seat forecast checks](forecasts.json)
