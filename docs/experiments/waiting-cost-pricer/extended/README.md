# Does the waiting-cost pricer win more games?

**Keep the pricer opt-in.** On 384 previously unplayed boards, stock v8 and the pricer both won **126/384 (32.81%)**. The same player won on every board under both policies. Of 161 eligible purchases, the pricer changed five. The earlier site-recovery rule changed 129 and won 119 games. The pricer's seven-win lead over that rule was **+1.82 percentage points** (paired 95% interval **−1.30 to +4.95**). The independent experiment fell short of the prespecified +2-point improvement over stock. [Full-game results and decision criteria](games/README.md)

| Matched full games | Boards | Stock v8 wins | Pricer wins | Earlier recovery rule wins |
| --- | ---: | ---: | ---: | ---: |
| Fresh boards against three v8 peers | 192 | 54 | 54 | 48 |
| Fresh boards against the mixed field | 192 | 72 | 72 | 71 |
| **Fresh boards combined** | **384** | **126** | **126** | **119** |
| Previous screen | 128 | 49 | 51 | 51 |
| Both panels combined, descriptive | 512 | 175 | 177 | 170 |

Both additional wins in the combined 512 boards came from the earlier screen. On the new boards, 379 of 384 stock and priced games had identical action histories. Their mean final scores (capped at ten) were 7.609 and 7.596, respectively. Average finishing places were 2.280 and 2.284. The empirical win-rate interval collapses to zero because resampling the observed boards can never produce a winner change. As a separate sensitivity, zero changes on 384 independent boards gives a **0.78%** one-sided 95% upper bound on the frequency of any change in the focal win outcome for similarly drawn boards and opponents. It is calculated as `1 − 0.05^(1/384)`. [Independent win and standings recount](standings.json) · [Reproduction](standings.py)

## How the experiment works

We tested the shipped pricer at commit `524225b9`. Both policies use the same v8 planner, public information, opening and trade pricing. Enabling the pricer allows it to replace the first eligible stock settlement with a blind development card. Every other decision uses ordinary v8. A matched board compares the same focal seat against the same three opponents across separate games. [Larger evaluation protocol](PROTOCOL.md) · [How the pricer decides](../README.md)

| Comparison | What it measures |
| --- | --- |
| 384 independent full-game boards, three arms | Effect on a player from setup to ten, including games with no eligible purchase. Half the tables have three v8 opponents. The other half have v8, an ore–wheat–sheep specialist and a port specialist. [Full-game results](games/README.md) |
| Another 384 independent boards screened for a purchase | Effect of the first move from the exact same position. Every card recommendation gets 16 matched futures per action. A prespecified random sample of settlement recommendations gets eight. [Position outcomes and actual resource payments](positions/README.md) |
| Points on those same continuations | Accuracy of the quantity the model prices, the extra victory points held at the end of this and the next two own turns. [Checkpoint measurements](horizon/README.md) |
| A Season 35 Division 1 championship draft | Port acquisition, port use and wins from the human's observed road and the inland alternative, across 48 new matched futures on each. [Championship board](championship/README.md) |

The 384 whole-game boards were reserved before the original 128-board screen. That screen fell below the advancement threshold. The maintainer requested this larger evaluation afterward. The new boards provide the primary result. The pooled 512 boards describe the combined record. The purchase forks and championship continuations have different sampling schemes and are reported separately. No human played a new game in this evaluation.

The effect on all games equals the fraction of games where the pricer changes a purchase multiplied by its win-rate effect on those games. This makes the override count as important as the headline win rate. For example, a rule that changes 5% of games must improve the focal win rate on those games by 40 percentage points to add two points overall. The larger decision sample measures that conditional effect with repeated futures.

## Which positions changed?

Of the 384 separately screened positions, 177 reached the choice. The pricer recommended a card on seven boards (three peer tables, four mixed tables). Its estimated advantage ranged from 0.058 to 0.098 points. In **all seven**, the Knight supplied the largest probability-weighted contribution to buying. Giving the Knight branch the settlement's value would cancel all seven overrides. One also depended on Road Building. These are explanations of the public quote before the draw. On this particular sample, even converting a loss into a win on all seven boards could add at most 1.82 percentage points across the 384 starts. [Selected boards and sample weights](positions/README.md)

From those seven positions, buying won **47/112** matched futures and settling won **43/112**. Buying improved four positions, tied one and hurt two. The difference of **+3.57 percentage points** had a 95% position-bootstrap interval of **−1.79 to +8.93**. On 24 sampled positions where the pricer kept the settlement, buying won **51/192**, against **54/192** for settling. The estimated advantage of the pricer over stock across all 384 starts was **+0.065 percentage points** (95% interval **−0.033 to +0.179**), using the incidence of changed purchases on this panel. These intervals resample boards with their matched futures together. [Position results and sampling weights](positions/README.md)

The seven decision states hold all players' hands fixed. Future rolls, the remaining deck order and steals vary. A second uncertainty check holds those seven states fixed and resamples their future outcomes. It gives **−6.25 to +13.39 percentage points** around the same +3.57 estimate. More distinct Army-race positions and more futures per position would each resolve a different source of uncertainty. [Fixed-position sensitivity](positions/fixed-futures.json)

The near-term economic forecast explains some of the decisions. On the seven buys it predicted a mean **+0.078 victory points** across the current and next two own turn ends. The observed mean was **+0.110** (95% interval **−0.065 to +0.307**). Delaying cost **0.96** resource cards compared with **0.98** forecast, and the focal player recovered the exact site within two own turns in **75%** of futures compared with **80%** forecast. On the sampled settlement recommendations the forecast favored settling by **0.474** points, above the observed **0.293**. [Checkpoint measurements](horizon/README.md) · [Production and recovery](positions/README.md)

![Predicted gains from buying a development card first versus actual near-term points and eventual wins on the same 31 positions](positions.png)

Each symbol represents one board, with 16 paired futures for card recommendations and eight for sampled settlement recommendations. The dotted vertical line is the purchase threshold. The dashed diagonal in the left panel marks a perfect near-term point forecast. The right panel shows how often the move changed who won. [Source data](horizon/summary.json)

### Two positions that explain the tradeoff

- **A Knight can buy just enough time.** On turn 63 of board 997786082, the agent had played two Knights and could settle vertex 32. It priced a blind card at 1.533 points versus 1.458 for settling. It recovered vertex 32 in all 16 card-first futures. In its one winning future, a Knight took Largest Army on turn 67, the player settled 32 on turn 71, upgraded it on turn 75 and drew the winning victory point on turn 87. Settling first won 0/16. [Position, quote and exact moves](horizon/README.md)
- **Recovering a vertex can still lose the race.** On turn 19 of board 997786259, the agent valued a card at 1.239 points and vertex 9 at 1.174. Delaying actually cost 2.50 resource cards on average compared with 1.61 forecast. Buying won 9/16 and settling won 10/16. In one paired future the card was an immediate victory point, but the agent waited until turn 35 to settle and lost on turn 64. The immediate-settlement line took Longest Road on turn 27, Largest Army on turn 39 and won with a city on turn 43. [Paired action histories](positions/cases.json)

The independent full games captured permanent denial too. On board 997784269 all four players had two points. The pricer bought a card, giving itself a 61% chance of recovering vertex 3 within two own turns. A rival settled adjacent to it on turn 50. The focal player finished with four points from the card line versus eight after settling immediately. The same rival won both games. On the other four full-game substitutions, the player acquired its original site on the very next own turn. [All five complete-game decisions](games/positions.json)

The Season 35 Division 1 championship draft offered a case with a concrete strategic destination. The pricer settled the exact 2:1 brick port on all 13 occasions when buying a card directly competed with that port, across 12 distinct chance sequences. On the observed opening road both agents reached the harbor 38/48 times and won 19/48. With the alternate inland road, both reached it 6/48 times and won 23/48. The human supplied the original board and opening and bought their first card before any settlement was legal. Bots played all continuations. [Reconstructed position, quote and continuations](championship/README.md)

## Previously recorded positions

The earlier site-recovery arena had already played both purchase orders on **768 other boards**. We reconstructed all 338 eligible menus with the released policy. The pricer bought 16 cards. Relative to stock it gained two wins and lost two, leaving both at **234/768**. The paired difference was **0.00 percentage points** (95% interval **−0.52 to +0.52**). They also tied within each field, 90/384 against peers and 144/384 against mixed opponents. These historical boards were available during earlier development. [Archived arms, replay method and verification](archived-games/README.md)

Across 99 archived decision positions with eight paired futures each, stock settling won 307/792 and following the pricer won 305/792. The Spearman correlation between the quoted card advantage and the observed win advantage was +0.026 (95% position-bootstrap interval −0.183 to +0.240). All five card recommendations needed their projected Knight contribution to clear the purchase threshold. The archival positions include decisions seen during development. [All prices, draw probabilities and matched outcomes](archive/README.md)

## What to test next

The subsequent four-turn Largest Army test ran 128 fresh boards. The Army rule and this pricer won the same 44 games, against 42 for stock. Both incremental wins drew a victory-point card. [Completed Army race experiment and game positions](../../largest-army-race/README.md)

Keep the projected production and exact-site recovery as inputs to planning. Every fresh card recommendation depended on the modeled value of drawing a Knight, across both the five full games and the seven positions. The next comparison should target **the race for Largest Army and the next city**. From positions where either purchase is legal, compare how soon each line can claim and hold Army, settle or upgrade the intended vertex, and whether the closest rival can reach ten first. Include positions both with and without two Knights already played. Freeze the candidate before using fresh positions and retain a representative full-game panel to measure how often it actually helps. [Card-face contributions](standings.json) · [Win, production and recovery outcomes](positions/README.md)
