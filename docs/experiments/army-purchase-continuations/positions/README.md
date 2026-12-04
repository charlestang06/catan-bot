# Buying a card or placing the exact settlement

The position study follows a matched pair from the same legal purchase menu. One branch takes the blind development card. The other places the exact settlement chosen by stock v8. After that move each player resumes its ordinary policy and trading behavior. Both branches draw from the same shuffled remaining deck and share indexed dice and steal randomness. Each ends at a native victory. The card's face is hidden from every purchase rule when it votes.

## Purchase decisions

The continuation rule changed one of 128 starts relative to stock or the prior Army rule. It favored the branch that won fewer times on all four modeled positions with unequal win counts. The fifth tied. With 12 futures per position these are noisy comparisons, particularly the one-win differences. Across all 24 sampled positions the candidate selected six empirical winners, eleven empirical losers and seven ties. The released waiting-price choices scored eight, nine and seven respectively. [Position summaries](summary.json) · [Frozen prices and all four policy choices](quotes.jsonl.gz)

| Comparator | Estimated change per 128 starts | 95% interval with positions fixed | Estimated change per 64 eligible menus |
| --- | ---: | ---: | ---: |
| Stock v8 | −0.07 pp | −0.39 to +0.26 pp | −0.13 pp |
| Previous four-turn Army rule | −0.07 pp | −0.39 to +0.26 pp | −0.13 pp |
| Released waiting-cost rule | −0.26 pp | −0.65 to +0.13 pp | −0.52 pp |

All six publicly race-relevant or disagreement positions were sampled. The other 18 positions were controls. Every observed changed decision occupied a cell containing exactly one board, so resampling positions within those cells yields a point interval. The table gives the remaining uncertainty from the matched chance futures at those positions. The independent arena measures whole-game strength. [Selection counts and probabilities](selection.json) · [Full-game evaluation](../arena/README.md)

### What actually converted into wins

| Exact site | Public position | Rule's choice | Forecast focal wins, card / settle | Native focal wins, card / settle | Held Army after four, card / settle |
| --- | --- | --- | ---: | ---: | ---: |
| 28 | Focal owns Army on four, rival also on four | Settle | 14% / 12% | 1 / 0 | 11 / 9 |
| 14 | Rival owns Army on three, focal also on three | Settle | 11% / 14% | 3 / 0 | 6 / 2 |
| 37 | Focal owns Army on three, nearest rival on one | Buy | 81% / 53% | 5 / 6 | 12 / 12 |
| 0 | Three seats on two Knights, award open | Settle | 0% / 16% | 8 / 4 | 9 / 3 |
| 32 | Focal has three points, seven-point rival leads | Settle | 0% / 0% | 0 / 0 | 5 / 0 |

Each action has 12 true-state futures per row. The frozen rule keeps the previous choice for predicted differences below 12.5 percentage points. Across these five positions buying won 17/60 and settling won 10/60. Buying led to holding Army at the checkpoint in 43/60 versus 26/60. The exact site stood in 44/60 versus 60/60 and a city was built in 22/60 versus 29/60. Across the complete 24-position sample the corresponding win totals were 66/216 versus 57/216. These forced-action counts describe the enriched sample. [Native victories, purchases and transfers](pairs.jsonl.gz)

- **Taking Army from an incumbent at 14.** Buying recovered the exact settlement by four turns in all 12 futures, and the focal player took Army by then seven times versus twice after settling. With seat 2 acting, final wins for seats 0, 1, 2 and 3 were **6, 3, 3, 0** after buying and **4, 6, 0, 2** after settling. Seat 3 was the original Army holder and shared the public lead with seat 1. All three card-first focal wins opened with a victory point. In two, seat 2 later took Army and built city 19 on turn 64, then upgraded the recovered settlement at 14 on turn 68 to reach ten. On the corresponding settle-first futures, seats 1 and 3 won. A third-party seat also won more often after buying. [Full paired records](pairs.jsonl.gz)
- **Chasing an open Army at 0.** The native card-first branches took Army eleven times, still held it after four turns nine times, and built the exact site eleven times. Settling immediately got a city on the named site ten times versus five after buying. The estimated Knight chance was 46.7%. A post-outcome audit found seven Knights in the 12-card sealed deck (58.3%). Eleven of the 12 actual draws were Knights. Even within those eleven matched futures the model predicted 0% focal wins after buying and 33% after settling, against eight and three realized wins. This identifies an error in the continuation forecast beyond uncertainty about the first draw. [Face-conditional forecast, sealed deck and outcomes](face-audit.json)
- **Defending an existing Army at 37.** The candidate's sole switch forecast a 27.8-point increase in focal wins. Both actions retained Army at the checkpoint 12/12. Buying recovered the exact site nine times, led to a city three times and won five times. Settling placed the site immediately, led to a city five times and won six. On the eight Knight-first pairs, the forecast favored buying 100% to 33%; each action actually won three. [Native position summaries](summary.json)

Across two positions, ten card-first futures displaced the root's rival Army holder by four turns. Conditional on those displacements, four card-first futures ended with a focal win, two with another public leader, and four with another rival. The original incumbent won zero. On those same ten tapes settlement-first produced two focal wins, two incumbent wins, three other public-leader wins and three other-rival wins. Selecting on an observed transfer is a retrospective description. The randomized forced-action comparison above includes all futures.

## Forecast calibration

The eight public worlds correctly identified many eventual winners across the five modeled positions. They ranked the two actions poorly for the focal player. First-place prediction accuracy with ties was 53.3% after buying and 61.7% after settling. Putting equal probability on the current score leaders gave 49.2% and 51.7%. The candidate's four-seat Brier scores were 0.631 and 0.469, compared with 0.750 for a uniform forecast. Its mean card-first win probabilities for seats 0–3 were 24%, 14%, 27% and 34%. Observed counts were 13, 12, 20 and 15 out of 60. For settlement-first the prices were 20%, 14%, 33% and 34%, against counts of 13, 10, 19 and 18. Five board positions provide limited information about calibration on unfamiliar boards. [All four-seat and field-specific scores](summary.json)

| Card-first event | All-face forecast | All-face observed | Prior Brier given Knight | Continuation Brier given Knight |
| --- | ---: | ---: | ---: | ---: |
| Newly claims Army by four | 30.8% | 40.0% | 0.121 | 0.000 |
| Holds Army at four | 68.0% | 71.7% | 0.190 | 0.108 |
| Builds a city by four | 25.4% | 36.7% | 0.265 | 0.363 |
| Reaches the exact site by four | 56.0% | 73.3% | 0.199 | 0.309 |
| Any rival wins by four | 47.6% | 46.7% | 0.187 | 0.276 |

The all-face columns cover all 60 futures. The paired Brier columns compare the two forecasts against the same 37 futures whose card-first action drew a Knight. Lower is better. The paired change in card-first Brier for Army acquisition was −0.121 with a position-resampled 95% range of −0.220 to −0.016. For recovering the exact site it was +0.110 with range +0.018 to +0.232. With five independent positions these ranges are descriptive. Across all 24 boards, the released two-turn recovery forecast averaged 67.9% and the exact site was acquired by then in 140/216 card-first futures, 64.8%. [Forecast scores, exact timings and bootstrap intervals](summary.json)

## Design and evidence

Of 128 starts, 64 qualified, including 31 peer tables and 33 mixed tables. All five Army triggers returned a public-world forecast. Before viewing the paired outcomes, we identified peer board 998733036, turn 48, vertex 14 for the incumbent-takeover comparison and peer board 998733050, turn 63, vertex 0 for the open-award comparison. The one candidate-versus-prior change occurred on mixed board 998733041, seat 0, turn 54, vertex 37.

The screen covered 128 fresh physical boards, with 16 for each focal seat and opponent-field combination. The peer field seats three stock v8 opponents. The mixed field seats one v8 opponent, an ore–wheat–sheep specialist and a port specialist. Only the first eligible stock menu on each board enters the sampling frame. The policy forecasts from the acting player's observation. The matched futures use the original table, its real private hands and each policy's accumulated memory. [Registration](PROTOCOL.md) · [Board identities](freeze.json)

Selection favors disagreements first, then public Army races, with controls from both fields. Each included board has a known selection weight. Aggregate decision values weight each sampled board by the number of eligible boards it represents. A pair's contribution is zero when the policies choose the same move. An ineligible start contributes zero to the all-start estimate. Win rates in the mechanism and calibration tables describe the enriched sample. The two bootstraps separately resample whole positions within their selection cells and matched futures within fixed positions. Neither interval represents both sources of uncertainty together.

The public forecast assumes all four players use v8 from the reconstructed position. The true mixed-field continuations preserve the two specialists. They also preserve the acting player's true history-dependent plans. Forecast error therefore includes differences in behavior as well as uncertainty about opponents' hands and future chance. A separate inspection of the sealed deck was conducted after the outcomes and never contributed to a price or selection. [Sealed-deck audit](face-audit.json)

Four own turns means the purchase turn and the next four turns of the acting player, up to 16 table turns later. A game that ends earlier uses its terminal Army owner. A new claim requires a focal player who did not hold Army at the root. A public rival leader includes each opponent tied for the highest rival score at the root. Winner counts retain the original four table-seat IDs. For a predicted tie at the highest win probability, top-choice accuracy gives equal credit to each tied seat. The four-seat Brier score sums squared probability errors across the four seats. Uniform 25% predictions score 0.75.

## Reproduce

Use the stock source from commit `262e7104923665f471d9c90c81bacb340b47218d` and place this experiment folder under its `docs/experiments` directory. Run from that checkout's root. This is how the study isolates the 94 registered runtime files from simultaneous development in the working copy. The frozen receipts check the model, previous comparators, simulation engine and selection inputs. The screen and selection phases rebuild the archived inputs. The first verification command rescores every recorded future. The second regenerates a pair to native victory from each observed combination of new-versus-prior decision direction and forecast availability.

```bash
export PYTHONPATH=src:.
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
study=docs/experiments/army-purchase-continuations/positions
.venv/bin/python "$study/panel.py" screen --workers 3
.venv/bin/python "$study/branches.py" select --workers 3
.venv/bin/python "$study/branches.py" play --workers 3
.venv/bin/python "$study/estimate.py" --verify
.venv/bin/python "$study/branches.py" replay
.venv/bin/python "$study/face_audit.py"
```
