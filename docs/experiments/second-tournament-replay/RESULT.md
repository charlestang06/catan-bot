# Tournament trade and planner replay audit

The frozen planner missed economically meaningful trades at a second Catan Community tournament. The broadcast shows two exchanges its autonomous proposer cannot express. On five separately archived human league games, substituting its trade or build choice for the recorded choice produced slightly fewer wins in a paired simulation. Five boards leave the performance difference unresolved.

## Catan Community tournament on TwoSheep

Daily Davbav identifies this December 2023 competition as seeded Catan Community play on handpicked boards. His description links 15 distinct tables. We froze those links before scoring, checked zero overlap with the 105 Season 35 Division 1 tables, and kept a separately documented final outside the 15. The current public viewer requests sign-in. The publisher-linked legacy guest viewer stayed on its loading screen. We obtained zero new full replay files. The caster’s highlights supply time-stamped evidence at two selected tables. Their inclusion probabilities and private hands are unknown. [Broadcast and game links](https://www.youtube.com/watch?v=AdQ8bj-N4kE) · [Caster’s event description](https://www.reddit.com/r/Catan/comments/18k5nl3/) · [Frozen manifest](manifest.json) · [Access record](replay-access.json)

| Recorded turn | Public exchange, from the active player’s perspective | Following action | Can the autonomous proposer express the terms? |
| --- | --- | --- | --- |
| Highlight 8, turn 54 | Yellow gave Red three sheep and one ore for one wheat | Yellow settled on 5 brick / 11 wood / 4 wheat, moving from 6 to 7 public points | No, four cards offered |
| Highlight 15, turn 56 | Teal gave Orange one wood for two brick, one sheep and one wheat | A second exchange with Orange | No, four cards requested |
| Same turn | Teal gave Orange one ore for one wood | Teal built two roads | Yes, subject to its other buying and pricing conditions |

The frozen proposer enumerates one or two cards offered for exactly one card requested. Even with perfect hand information it could match **at most one of these three executed prices** when proposing as the active player. The footage establishes neither who opened negotiations nor which alternative would have won. It supports no whole-tournament frequency or performance estimate. [Yellow before the exchange](https://www.youtube.com/watch?v=AdQ8bj-N4kE&t=758s) · [Yellow’s settlement](https://www.youtube.com/watch?v=AdQ8bj-N4kE&t=760s) · [Teal’s exchanges](https://www.youtube.com/watch?v=AdQ8bj-N4kE&t=79s) · [Frozen-code price check](video-shapes.json)

## Five four-player STAC league games

We used every named competitive game in Season 2 League 5, games 1 through 5. These were human research-league participants of mixed experience. We froze the current primary working-copy default, public-planner-v5 with protected-pricing-v1, including its uncommitted v5 changes, and used corrected Catanatron at ecf9311. There was no fit to either source. The named shipped planner's proposer and response policy are the subjects of this comparison. [Corpus](https://www.irit.fr/STAC/corpus.html) · [Gameplay database](https://github.com/sorinMD/StacSettlers/tree/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database) · [Policy identity](policy-identity.json) · [Protocol](protocol.json)

### Full-game return from one changed decision

Each comparison starts before the first qualifying action of its kind on each of five boards. One arm forces the recorded action, the other uses the frozen planner including its actual proposal window. Both then use the same focal policy, clockwise mixed heuristic/ore-wheat-sheep/port opponents and paired future dice, steals and development deck. An affordable root trade receives conditional acceptance in either arm. The outcomes estimate the game value of that single choice under those assumptions.

| Decision | Changed choices | Planner wins | Recorded-choice wins | Difference in percentage points | 95% whole-board interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| First paid build or card purchase | 2/5 | 9/40 | 12/40 | −7.5 | −22.5 to 0 |
| First completed domestic trade | 5/5 | 12/40 | 14/40 | −5.0 | −25 to +15 |
| First settlement | 4/5 | 15/40 | 18/40 | −7.5 | −55 to +27.5 |

All 120 pairs reached a terminal winner, and an independent rerun reproduced every paired record apart from timing. Eight chance tapes per root give 208 distinct completed simulations because 32 pairs had identical choices. The one-sided 95% lower limits were −22.5, −22.5 and −50 points respectively. Each misses the predeclared five-point noninferiority margin. There were five independent layouts against a predeclared minimum of ten. Decision latency across the five board medians was 3.64 ms, 0.21 ms and 49.03 ms respectively. [Full paired outcomes and reproduction](stac-continuations/README.md)

In game 4 the active seat had one sheep, four wheat and two ore. The human traded sheep for wheat, banked four wheat for one ore, and ended the turn. The planner proposed sheep for ore, which could fund an immediate city. The recorded branch won two of eight paired continuations and the planner branch won zero. The eight tapes are too few to settle the value of this individual trade. [Per-deal diagnosis](trade-diagnosis.json)

### Actual offers and replies

The five games contained 56 distinct machine-recorded offers and 51 explicit offer–recipient replies. Twenty directed proposals had a verified before-hand, public board, turn and legal menu suitable for comparison. All 20 also matched the native replay on board, actor hand, public state and menu after seating was aligned. With native player-visible beliefs and event history, the frozen proposer matched **2/20 exact offers including partner**, versus **1/20** for the previous one-card goal scorer. The terms alone matched 4/20 versus 2/20. The exact-match difference was +5 percentage points with a five-game bootstrap interval of −11.1 to +30.8. On the 17 positions where the deployed driver actually had an offer opportunity remaining, the counts were 1/17 versus 0/17. [Explicit trade decisions](STAC-TRADES.md) · [Native matched positions](stac-native-trade-overlap.json)

Player-visible history materially changed partner selection. Removing only the history and beliefs reversed the ranking on exactly the same 20 offers. The current proposer then matched 0/20 exact offers and the earlier proposer matched 3/20. That check illustrates why a board-and-hand capture alone can give a misleading verdict about the deployed model. [Native matched positions and ablation](stac-native-trade-overlap.json)

Of 51 explicit replies, 46 qualified as voluntary, state-verified choices and 45 fell within a complete native prefix. With the recipient’s own hand, public history and exact accept/reject menu, the warmed planner accepted **41 of 44 human accepts** and rejected **the sole affordable human refusal**. It matched 42/45, as did a simple card-count rule. Always accepting matched 44/45. The additional wire-only case brings agreement to 43/46 in that representation. Three further explicit refusals were unaffordable and two accepts failed independent public count checks. Rejection skill remains poorly measured. [Recipient audit](STAC-TRADES.md)

### Planner decisions and recorded exchanges

The audit saved **1,232 actor-visible pre-action observations** across the five games. It replayed three games to a winner. On game 3 action 222 and game 5 action 281, the source awarded wheat that brought total wheat in players’ hands to 20 and 21 respectively. The target simulator has 19. Scoring stopped at these discrepancies. No later states from those games enter the native comparison. Private draws and steals from the referee record were applied only after scoring the public choice. The engine then produced the next actor’s own observation. The native menus are exact for the target agent’s rules. STAC also supported negotiation, bank undo and compound exchanges. [Player views](player-views/) · [Per-game coverage](stac-planner-summary.json) · [Source game rules](https://github.com/sorinMD/StacSettlers/blob/8185c5e8fb3d8feee5557e83d398423d92d9cc38/src/soc/game/SOCGame.java)

The planner chose the same exact action on **271/624 discretionary, non-roll ordinary planner decisions**. The action kind agreed on 454/624. Median decision time was 0.86 ms, with a 95th percentile of 13.19 ms. On 218 ordinary paid builds or purchases it matched the kind 183 times and the exact action 132 times. The splits show where the location matters.

| When the recorded action was | Exact matches | Action kind matched |
| --- | ---: | ---: |
| City | 31/36 | 36/36 |
| Settlement | 39/46 | 43/46 |
| Development purchase | 38/47 | 38/47 |
| Paid road | 24/89 | 66/89 |
| Initial settlement | 15/40 | 40/40 |
| Initial road | 17/40 | 40/40 |

The full source has 47 completed two-party resource transfers. The native prefixes cover 46. Across 697 ordinary post-roll decisions the isolated price selector matched the terms and partner on 2/46 completed trades, compared with 1/46 for the previous one-card proposer. The deployed driver gives the agent one proposal opportunity per turn. At those first windows, 37 recorded exchanges were next. The frozen proposer issued 15 offers on those 37 and matched one exactly. The previous proposer matched zero. Across all 329 first windows the frozen proposer issued 54 offers. These are completed-transaction and timing comparisons. A recorded build or end-turn supplies no label for how a person would respond to an unmade offer. [Decision rows](stac-planner-actions.jsonl.gz) · [Pricing summaries](stac-planner-summary.json)

Only 8/37 first-window deals newly enabled a city or settlement. Fourteen newly enabled a road or development purchase without unlocking either point build. Fifteen opened no new type of paid build immediately. Among the proposer’s 22 abstentions, eight human deals newly enabled a road and five newly enabled a development purchase. In game 2, event 141, seat three exchanged wheat for brick and built a road on the next action. The hand also satisfied a settlement recipe, but there was no connected legal settlement site. [Trade diagnosis and individual cases](trade-diagnosis.json)

The final verification reproduced all 1,160 ordinary planner labels and confirmed that the warmed actor proposer returned the stored recommendation on all 697 eligible decisions. [Verification](verification.json) · [Reproduction guide](REPRODUCE.md)

**Next experiment.** Test one additional candidate that funds a road toward a reachable settlement site, retaining the current win guard and existing candidates. A separate comparison can test wider prices on unchanged build objectives. Reserve an untouched event for both comparisons. This league is now diagnostic data.
