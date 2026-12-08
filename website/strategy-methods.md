# Evidence and data for the Catan strategy paper

[Return to the illustrated paper](catan-strategy.md)

## Which games count?

| Evidence | Games and boards | What was measured |
| --- | --- | --- |
| Released V13 in its original mixed table | 48 games on 12 development boards, 64 on 16 repeat boards, 640 on 160 confirmation boards. Four focal seats per board, 752 V13 games in total. | Paid build sequences, turn of first city or settlement, awards, finishing purchases and full-game outcomes. |
| TwoSheep Champs Season 35 Division 1 | 105 distinct completed four-player games with 840 verified setup placements. | Human drafts, starting grants and completed exchanges. The archive has 1,366 domestic trades and 1,923 bank or port exchanges. It contains no comprehensive record of refused proposals. |
| New V13 observations | 64 completed games on 16 fresh boards, V13 in every seat. | Complete setup, moves, own hands, legal robber targets, offers, settlements and port access. The referee recorded 1,031 V13 invitations and 567 paid deals on its own turns. |
| Opening comparisons | 64 further fresh boards, with a seat-one and a seat-four pair on every board. | One changed opening rule in the relevant seat, followed by ordinary V13 play. Identical prescribed openings share their exact stock continuation. |

The 752 archived games concern a particular field of one native V12 and two V11 posterior-counteroffer opponents. The new games use the same opponent lineup and production market. The referee allows up to three outgoing proposals per turn, clockwise replies, public counter terms, and public bank and discard information. Domestic negotiation at a human table can differ. Each seat is numbered by draft order, beginning at one. Ordinary turn timing counts from the first post-setup roll. [Released V13 and market rules](v13.md) · {repo}`Tournament records <docs/experiments/tournament-replays-2026-12-02/RESULT.md>`

The original matched confirmation is a check on how broadly to read V13’s habits. All 1,920 games across its three arms resolved. V13 won 231 of 640 seats, V12 won 240, and V11 won 119. Against V12, V13 gained 19 wins and lost 28, a difference of −1.41 percentage points (95% whole-board interval −3.59 to +0.63). Against V11 it gained 168 and lost 56, a difference of +17.50 points (+13.13 to +21.88). V13’s bidding-through-next-move time was 97.98 ms at the median and 254.20 ms at the 95th percentile. Fifteen V13 assignments logged a worker fallback. The archived independent grader verified the confirmation and its raw payments. {download}`Grader output (JSON) <../research/beginner-strategy/data/confirmation-grade.json>` · {download}`Portable confirmation and verifier (ZIP) <../research/beginner-strategy/data/confirmation.zip>`

## Measurement and uncertainty

**Opening experiments.** The first-seat alternative holds the first placement fixed and checks all 36 first-roll combinations for every legal last settlement. It maximizes the chance that the grant and production can directly pay a road, development card, or city. A settlement hand also covers the road cost. It retains V13’s preference on a tie, then uses vertex order if another site must be chosen. Fourth seat swaps its two site-and-road pairs only when the alternative order newly grants wood and brick. The second arm sees only that uninterrupted draft sequence. Opponents can respond to the resulting board during their own return picks. The 4,000-step cap, policy, checkpoints, treatments, and outcome definitions were fixed before confirmation. The detailed tape reproduced all four seats of an archived release board on winners, scores, step counts, purchases, awards, and market receipts. {repo}`Frozen protocol <research/beginner-strategy/PROTOCOL.md>`

For the opening estimates, each observation is the difference between two games on the same board in the same seat. The whiskers are 95% percentile intervals from 10,000 whole-board resamples. A *gain* means only the alternative achieved the outcome on that board. A *loss* means only stock V13 did. The two seat tactics answer separate questions. The historical controls and championship boards do not contribute to these intervals.

```{include} strategy-opening-results.inc
```

```{include} strategy-panel-audit.inc
```

**Price and availability.** One price observation is one settled player deal buying a single resource type, using the actual payment. Divide total cards paid by units received, then average the per-deal ratios. A two-for-two deal for two ore has price 1. Mixed-resource payments are valid. Receipts containing multiple resource types are excluded because their individual prices are unknown. The human buyer is the active trader as identified in the replay. Bot prices use V13 as the active buyer. Deals concluded on other players’ turns are outside this measure.

An offer counts as successful if it initially requests just one resource type and the final paid terms deliver at least one unit of that type. Each posted invitation counts once regardless of the number of recipients or replies. An unanswered offer stays in the denominator. The exporter separately reconciles every game’s own offers, paid deals, and total cards given and received to the referee. Round windows span 20 normal turns. The 21+ window combines the remaining rounds. To avoid drawing a trend from isolated transactions, a plotted point needs eight observations on four boards. The tables retain sparse cells. We resampled whole physical boards within each cohort 10,000 times, including boards still in play that had no relevant transaction. The late windows increasingly describe longer games.

**Expansion and the robber.** A site opportunity is one legal empty intersection connected to V13’s roads at the end of a turn, with a settlement piece remaining. It can recur on a later turn and includes sites whose recipe is currently unaffordable. A direct rival can occupy the site or a neighboring site using existing roads. The next group needs one added road. We follow the site until the next V13 roll and report game-ending censoring separately. For robbery, the public leader has the highest visible score at the table. We count decisions where both a leading opponent and a lower-scoring rival could be robbed somewhere on the legal menu. They may occupy different hexes. A joint lead can include V13. The board illustration uses expected production with a stationary robber, a full bank, and ordinary dice.

**Development and the finish.** Ordinary paid purchases exclude free setup and Road Building placements. The 752-game finish table first identifies awards acquired by V13 on its winning turn. If it took none, it reports the last paid purchase. An award on the winning turn can occur before the final scoring action. A change of holder requires two distinct owners during the game. In the fully recorded games we separately reconstructed the final crossings of nine and ten actual focal points from builds, title transfers, and own hidden victory-point draws. A two-point award can supply both crossings. Advice about opponents uses only public information.

**Examples and graphs.** The tournament diagram uses the recorded wheat-versus-road-materials draft. The other examples use the first qualifying game, in board and seat order. They show a robber decision with a sole leader and alternatives, an affordable player exchange that covers a missing ingredient for a verified subsequent build while a maritime alternative exists, and a win with two scoring actions on the final turn. These examples illustrate decisions. The aggregate charts include losses and all qualifying events. Figure design draws on Cole Nussbaumer Knaflic’s guidance on direct labeling, focused comparisons and annotation. [Storytelling with Data book companion](https://www.storytellingwithdata.com/book/downloads) · [Small-multiple design example](https://www.storytellingwithdata.com/blog/2020/1/21/a-small-multiple-makeover-for-a-big-range-problem)

{repo}`Reproduce the figures and games <research/beginner-strategy/README.md>` · {repo}`Analysis code <research/beginner-strategy/analysis.py>` · {repo}`Plotting code <research/beginner-strategy/figures.py>`

The per-game downloads preserve the inputs behind the figures. The enrollment record includes model and evaluator identities, rule manifests, and the cache keys for each board. {download}`752 archived games <../research/beginner-strategy/data/released.jsonl.gz>` · {download}`64 full game tapes <../research/beginner-strategy/data/observed.jsonl.gz>` · {download}`128 matched opening pairs <../research/beginner-strategy/data/pairs.jsonl.gz>` · {download}`Enrollment and identities <../research/beginner-strategy/data/enrollment.jsonl.gz>` · {download}`SHA-256 checksums <../research/beginner-strategy/data/SHA256SUMS>`

## Walkthrough positions

Use the board and draft seat to find each recorded example in the downloads above. Personal turns count from the end of setup. The two-road opening budget and round-12 wheat negotiation in the guide are illustrative hands.

| Decision in the guide | Record | Where to look |
| --- | --- | --- |
| First seat’s last pick | Matched board 1976308102, seat 1 | Compare the second settlement’s grant, dots and first-turn purchase in the two arms. |
| Fourth seat’s order | Championship replay `-Nrm7BoVvcNpjphoWSgU`, seat 4 | The fourth and fifth picks are consecutive. The player builds a road on their first turn. |
| Contested settlement | Observed board 1976308005, seat 4, personal turn 5 | Road 20 reaches vertex 15. On the next turn seat 1 settles on neighboring vertex 4. |
| Robber target | Observed board 1976308000, seat 1, personal turn 7 | Brick hex 3 and wood hex 4 both offer a steal from the five-point leader. |
| Trade for a city | Observed board 1976308001, seat 2, personal turn 10 | The purchase of one ore for two sheep leaves the city affordable. |
| Midgame city | Observed board 1976308000, seat 4, personal turn 9 | The hand covers a city, a settlement or a development card. V13 upgrades vertex 4. |
| Finishing turn | Observed board 1976308002, seat 1, personal turn 13 | Three roads, two ore-port trades and a settlement take V13 from seven points to ten. |

## Opening board data

Across the 105 fourth-seat drafts, reversing the order keeps the same two sites. The table compares what their second settlements would give immediately. Wood plus brick funds one road.

{download}`Download fourth-seat ordering counts (CSV) <strategy-figures/grant_order.csv>`

```{csv-table} Starting hands with both road materials
:file: strategy-figures/grant_order.csv
:header-rows: 1
:class: strategy-table
```

{download}`Download tournament starting hands (CSV) <strategy-figures/opening_board.csv>`

```{csv-table} Tournament starting hands
:file: strategy-figures/opening_board.csv
:header-rows: 1
:class: strategy-table
```

## Draft data

```{figure} strategy-figures/draft.svg
:alt: Production dots by first and second pick, distinct resources and starting cards for four seats in championship and V13 games.

Championship first seats averaged 11.6 dots on the first pick and 8.2 on the return. The fourth seat’s two picks averaged 10.3 and 9.9.
```

{download}`Download starting sites by seat (CSV) <strategy-figures/draft.csv>`

```{csv-table} Starting sites by seat
:file: strategy-figures/draft.csv
:header-rows: 1
:class: strategy-table
```

## Purchase data

{download}`Download first two paid purchases (CSV) <strategy-figures/purchases.csv>`

```{csv-table} First two paid purchases
:file: strategy-figures/purchases.csv
:header-rows: 1
:class: strategy-table
```

{download}`Download first new settlement or city by personal turn (CSV) <strategy-figures/timing.csv>`

```{csv-table} First new settlement or city by personal turn
:file: strategy-figures/timing.csv
:header-rows: 1
:class: strategy-table
```

## First data

```{figure} strategy-figures/first.svg
:alt: A first-turn purchase was covered by the starting hand in six usual openings and 17 buy-ready openings. The first roll covered five and two additional purchases, respectively.

Each opening used the same 64 boards. This breakdown shows which first purchases were already affordable at setup.
```

{download}`Download affordability of the actual first purchase (CSV) <strategy-figures/first_hand.csv>`

```{csv-table} Affordability of the actual first purchase
:file: strategy-figures/first_hand.csv
:header-rows: 1
:class: strategy-table
```

## Paired data

```{figure} strategy-figures/paired.svg
:alt: Paired percentage-point differences and 95% intervals for the first- and fourth-seat opening rules, including each rule’s win rate.

The dots show the alternative opening’s rate minus the usual opening’s rate. The horizontal lines show the 95% board-bootstrap intervals. For example, eight extra first-turn purchases across 64 boards produce a 12.5-percentage-point increase.
```

{download}`Download matched outcomes and 95% intervals (CSV) <strategy-figures/paired.csv>`

```{csv-table} Matched outcomes and 95% intervals
:file: strategy-figures/paired.csv
:header-rows: 1
:class: strategy-table
```

## Race data

{download}`Download threat at completed settlements (CSV) <strategy-figures/claims.csv>`

```{csv-table} Rival reach when V13 settled in the original games
:file: strategy-figures/claims.csv
:header-rows: 1
:class: strategy-table
```

{download}`Download status at the next V13 turn (CSV) <strategy-figures/risk.csv>`

```{csv-table} Status at the next V13 turn
:file: strategy-figures/risk.csv
:header-rows: 1
:class: strategy-table
```

## Robber board data

{download}`Download expected cards blocked per 36 rolls (CSV) <strategy-figures/robber_board.csv>`

```{csv-table} Expected cards blocked per 36 rolls
:file: strategy-figures/robber_board.csv
:header-rows: 1
:class: strategy-table
```

## Robber data

```{figure} strategy-figures/robber.svg
:alt: V13 stole from the sole public leader in 70 of 109 eligible decisions and a joint leader in 55 of 84.

This comparison requires a lower-scoring rival and a public leader somewhere on the legal robber menu. The two victims can be on different hexes.
```

{download}`Download eligible victim choices (CSV) <strategy-figures/robber.csv>`

```{csv-table} Eligible victim choices
:file: strategy-figures/robber.csv
:header-rows: 1
:class: strategy-table
```

## Price data

{download}`Download cards paid per card acquired (CSV) <strategy-figures/price.csv>`

```{csv-table} Cards paid per card acquired
:file: strategy-figures/price.csv
:header-rows: 1
:class: strategy-table
```

## Fill data

```{figure} strategy-figures/fill.svg
:alt: Five panels show the share of V13 requests for each resource that secured at least one card of that type by round.

Unanswered offers count in these denominators. In rounds 11–15, 13 of 37 ore requests succeeded, compared with 18 of 25 wheat requests.
```

{download}`Download share of offers securing the requested resource (CSV) <strategy-figures/fill.csv>`

```{csv-table} Share of offers securing the requested resource
:file: strategy-figures/fill.csv
:header-rows: 1
:class: strategy-table
```

## Channel data

```{figure} strategy-figures/channels.svg
:alt: Player, matching-port, generic-port and bank transactions by round, split by whether V13 held a port.

Count transactions within each round window. Some games end before the later windows, and access to a port can change during play.
```

{download}`Download completed exchanges by access and round (CSV) <strategy-figures/channels.csv>`

```{csv-table} Completed exchanges by access and round
:file: strategy-figures/channels.csv
:header-rows: 1
:class: strategy-table
```

## Trade data

{download}`Download all options from the recorded hand (CSV) <strategy-figures/trade_example.csv>`

```{csv-table} All options from the recorded hand
:file: strategy-figures/trade_example.csv
:header-rows: 1
:class: strategy-table
```

## Spend data

{download}`Download paid purchases by visible score (CSV) <strategy-figures/spend.csv>`

```{csv-table} Paid purchases by visible score
:file: strategy-figures/spend.csv
:header-rows: 1
:class: strategy-table
```

## Finish data

{download}`Download winning-turn categories (CSV) <strategy-figures/finish.csv>`

```{csv-table} Winning-turn categories
:file: strategy-figures/finish.csv
:header-rows: 1
:class: strategy-table
```

{download}`Download changes of title holder (CSV) <strategy-figures/awards.csv>`

```{csv-table} Changes of title holder
:file: strategy-figures/awards.csv
:header-rows: 1
:class: strategy-table
```

{download}`Download final crossings of nine or ten points in traced wins (CSV) <strategy-figures/last_points.csv>`

```{csv-table} Final crossings of nine or ten points in traced wins
:file: strategy-figures/last_points.csv
:header-rows: 1
:class: strategy-table
```

## Closing data

{download}`Download endgame board shown in the paper (CSV) <strategy-figures/closing_board.csv>`

```{csv-table} Endgame board shown in the paper
:file: strategy-figures/closing_board.csv
:header-rows: 1
:class: strategy-table
```
