# Does pricing a settlement delay win more games?

**Stock v8 and priced v8 each won 126/384 boards (32.8%). Every board had the same winning player under those two policies.** The pricing rule saw 161 eligible decisions, accepted the card at five, and kept the other 156 settlements. Stock and priced had identical complete game records on 379/384 boards. The earlier recovery rule bought 129 cards and won 119 games. The extension missed the prespecified +2 percentage-point gain and positive lower confidence bound. [All three policies on every board](games.jsonl.gz) · [Criteria and results](summary.json)

| Opponents | Boards | Stock wins | Priced wins | Recovery-rule wins | Priced minus recovery, percentage points (paired 95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 192 | 54 | 54 | 48 | +3.13 (−1.04 to +7.29) |
| V8, ore–wheat–sheep and port specialists | 192 | 72 | 72 | 71 | +0.52 (−4.17 to +5.21) |
| All | 384 | 126 | 126 | 119 | +1.82 (−1.30 to +4.95) |

The pricer gained zero focal wins and lost zero against stock in both fields. A bootstrap drawing exclusively from these 384 observed boards therefore returns a zero-width interval. As a separate sensitivity calculation, observing zero switches in 384 independent boards gives a one-sided 95% upper bound of **0.78%** for the frequency of a focal win/loss switch under the same board distribution, opponent mix and matched-chance setup (`1 − 0.05^(1/384)`). Both improvements and regressions in another field remain possible. Versus the recovery rule the pricer gained 22 wins and lost 15 (exact two-sided paired p = 0.324). All seven net wins came from the 126 positions where the recovery rule bought a card and the pricer retained stock’s settlement. [Paired outcomes and exact tests](summary.json)

Mean final capped VP was **7.596** for priced, **7.609** for stock and **7.534** for the recovery rule. Mean tied place was **2.284**, **2.280** and **2.309**, respectively. Across both the old screen and the new extension, priced won **177/512**, stock **175/512** and the recovery rule **170/512**. Priced versus stock was **+0.39 percentage points** in that descriptive pool (paired 95% interval **0.00 to +0.98**). Both incremental wins occurred in the original screen. [Standings, strata and pooled estimate](summary.json)

## Every time the pricer bought the card

| Board | Field | Turn / vertex | Settlement-first / card-first projected VP | Predicted recovery within two own turns | Actual site and game result |
| --- | --- | --- | ---: | ---: | --- |
| 997784217 | Mixed | 46 / 22 | 1.669 / 1.743 | 97.5% | Settled 22 next own turn. Both policies won with 10. |
| 997784232 | Peers | 42 / 34 | 1.348 / 1.481 | 92.6% | Settled 34 next own turn. Both finished with 4 and lost. |
| 997784269 | Mixed | 28 / 3 | 1.240 / 1.332 | 61.0% | Rival settled adjacent vertex 12 on turn 50 and won. Priced finished with 4, stock with 8. |
| 997784306 | Peers | 43 / 6 | 1.238 / 1.396 | 87.7% | Settled 6 next own turn. Both lost to the same rival. Priced finished with 6, stock with 7. |
| 997784383 | Mixed | 33 / 36 | 1.290 / 1.506 | 73.2% | Settled 36 next own turn. Both policies won with 10. |

The model valued a Knight as the best or joint-best face on four of the five purchases. On **997784269**, the four players each had two points. The focal hand held one wood, two brick, one sheep, one wheat and three ore. The pricer predicted the delay would cost 1.57 wood and 0.33 wheat. Road Building, which it gave an 8.7% draw probability, had the highest modeled conditional value. The complete board illustrates a consequential loss of access even when the winner is unchanged. On **997784383**, the pricer's largest favorable margin was about 0.216 VP; it recovered the site in one turn and reproduced the stock win. Each row reflects one full-game chance continuation. [All five positions, prices and outcomes](positions.json)

Four of the five priced deferrals recovered the exact site by the next own turn. In the broader 131 decisions for which at least one of the experimental policies actually bought a card, the pricer's mean predicted two-turn recovery was **83.0%**, against **95/131 (72.5%)** observed. That cohort is selected by the two rules, and these records contain only one continuation per board. [Observed card-first recoveries](summary.json)

## What the comparison measures

All 384 boards were assigned before the original 128-board screen. The original experiment stopped after its screen missed the threshold. The maintainer subsequently requested a larger evaluation. This extension used the original reserved assignments in order, with the same three policies, unchanged code and the original thresholds for interpreting performance. The 384-board estimate is independent of the 128 observed results. Combining the two describes all boards played to date. [Extension protocol](PROTOCOL.md) · [Original screen](../../arena/README.md) · [Original 512-board schedule](../../arena/freeze.json)

Each layout was played from setup three times. The focal player was stock v8, the older rule that defers a site judged safe and recoverable, or v8 using the waiting-cost pricer. The focal seat rotated, with 48 independent layouts per opponent field and seat. The three arms of a board shared dice, steals, board, first player and initial deck. The other players were either three v8 peers or one v8, one ore–wheat–sheep specialist and one port specialist. Each player executed its own trades. Source integrity, public decision legality, native winners, all final scores, shared chance and the action prefix before an intervention were checked. [Source receipt](freeze.json) · [Collection and scoring](run.py)

Win-rate intervals use 20,000 paired resamples of complete boards, stratified by field and focal seat. The two-sided exact paired test conditions on differences in focal wins. Site-recovery percentages within a policy’s card purchases describe the particular cases where it chose to wait. Tied placement is based on terminal VP with ties sharing their average rank. [Full per-board journal](games.jsonl.gz) · [All comparisons and eight strata](summary.json)

## Reproduction

Run the following commands at the repository root with the locked local environment. The replay checks all three arms on the first board from each field plus the first card purchase, gained win and lost win when present. The position inspector independently counts all focal wins, checks price arithmetic against the original player’s draw probabilities and extracts every priced substitution.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
folder=docs/experiments/waiting-cost-pricer/extended/games
.venv/bin/python "$folder/run.py" score
.venv/bin/python "$folder/run.py" replay
.venv/bin/python "$folder/inspect_positions.py" verify
```

Use `run.py play --workers 4` to regenerate the 1,152 games on the fixed boards. [Every substituted purchase](positions.json)
