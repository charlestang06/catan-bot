# Choosing a settlement road, a Monopoly declaration and a robber victim

The experiments change how the released four-player v8 chooses an award road, declares a Monopoly resource or moves the robber. Each pair receives the same board, seat, opponents, original deck and turn-indexed chance tape. The peer field contains three copies of v8. The mixed field contains v8, an ore/wheat/sheep specialist and a port specialist. A gain means the intervention turned a focal loss into a win. [Previous evidence and selection of the three decisions](../v8-routes-to-ten/README.md) · [Comparison design](PROTOCOL.md)

## Matched whole games

Keep stock v8 as the tournament candidate. None of the four policy comparisons on fresh boards qualified for its independent confirmation. The three initial screens used 240 distinct boards, including the 64 shared between the two robber policies. The revised road policy played a separate 64-board test, bringing the competitive total to **304 distinct boards**. A further 64 stock-only boards tested the resource estimates. [Schedules and independent scoreboard](scoreboard.json)

| Policy comparison | Distinct boards | Stock wins | Candidate wins | Changed games | Focal wins gained / lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Equivalent award road, protect every funded plan | 96 | 35 | 35 | 1 | 0 / 0 |
| Equivalent award road, allow a fully paid last step | 64 independent | 26 | 25 | 6 | 0 / 1 |
| Choose Monopoly resource by funded purchases | 80 | 28 | 28 | 0 | 0 / 0 |
| Enumerate each possible stolen card | 64 | 21 | 21 | 11 | 1 / 1 |
| Weight those same hands using public beliefs | Same 64 | 21 | 21 | 11 | 1 / 1 |

Replaying the revised road rule on the original 96 road boards gave a different result. It changed thirteen games, gained two wins and lost none, finishing **37/96 versus 35/96**. The paired 95% interval was 0.00 to +5.21 percentage points. On its separate 64 boards it went the other way, **25/64 versus 26/64**, with an interval of −4.69 to 0.00. Across the three games whose focal winner flipped, the successful branch held Longest Road at the end. None of the revised branches settled its intended site in those games. The frozen advancement decision used the 64 independent boards. [Shared-board results](roads/funding-shared-summary.json) · [Independent results](roads/funding-independent-summary.json)

The first road policy saw 37 equal-award opportunities on 35 boards and changed one edge. Eight were above its score limit, four others lacked settlement pieces and 24 were protected solely by the completed funding commitment. On the revised policy's independent panel, six roads changed. Stock held the award at the end of five of those games, the new player in three. The new player reached its named site in zero of six, stock in one. Monopoly offered eight genuine declaration comparisons. Stock's resource ranked first in all eight, seven strictly and one in a tie. The override margin and the value assigned to saving the card suppressed zero changes. The two robber weightings produced identical play across the entire panel. Each gained one game against three peers and lost one in the specialist field. The additional four futures at two changed robber decisions also tied, one win apiece. [Road results](roads/README.md) · [Every fresh Monopoly comparison](monopoly/opportunities.json) · [Defensive outcomes](robber/README.md)

## What changed in the players

- **Roads.** When several paid roads immediately take Longest Road at the same trail length, the road actor evaluates the exact settlement sites each edge brings closer, how often the player can afford the route, and whether a rival can close the site. The first version keeps every funded stock commitment. The second can change the last, fully paid edge of a commitment when the immediate scoring opportunity is preserved. Both change at most one road. [Road experiment](roads/README.md)
- **Monopoly.** The player evaluates all five declarations across the same possible hidden hands. It prices builds and exchanges on the current turn, then a further spending opportunity one own turn later. It can change stock's declaration or play a held card when stock would pass. Existing protected finishes take precedence. [Monopoly experiment](monopoly/README.md)
- **Robber.** For each legal victim and hex, the player enumerates every resource it could steal, weighted by its abundance in each hypothetical hand. It tests which rivals could still pay, including port trades, old cards, two-road award finishes and a possible winning development purchase. Two variants use the same possible hands and differ in the weights assigned to them. [Robber experiment](robber/README.md)

## What the exact replays show

**Taking the right road did not mean predicting the right site.** On board 811260029, roads 29, 30, 34 and 64 all immediately took Longest Road. Stock selected 34. Its funding controller marked that road committed even though it was fully paid and had no remaining steps. The stricter experiment kept 34. The revised experiment selected 30 because it priced a route to settlement 25. Ordinary v8 actually settled 24 and 26, then won with Largest Army. The edge choice alone reproduced the original winning history. Vertex 25 was never settled. [Exact forecasts and native branches](roads/funding-known-case.json)

On four extra dice and theft sequences from the same position, road 30 reached settlement 26 three times and won twice. Stock road 34 never reached 26 and won once. Neither branch reached the new model’s named site 25. Those continuations support valuing access to more than one neighboring settlement when choosing a road. [Matched forks from the historical road](roads/forks.jsonl.gz)

The roads below are adjacent on the actual board. Stock and the revised policy both eventually settled vertex 24. Settling there closed the adjacent site at 25 under the distance rule. Edge 30 still provided the connection for road 31 into the open site at 26.

```mermaid
flowchart LR
    v7["Vertex 7"] ---|"Road 34 · stock on turn 36"| v24["Vertex 24 · settled in both games"]
    v24 ---|"Road 30 · revised on turn 36"| v25["Vertex 25 · projected site"]
    v25 ---|"Road 31 · revised on turn 56"| v26["Vertex 26 · settled on turn 60"]
```

The historic league recordings show when this reasoning can succeed. In `s1-league2-game2`, seat 2 could take the same award with road 67, 37 or 38. Only 67 passed the model's funding and site-denial checks. The human built 67 on turn 28 and settled the exact projected vertex, 50, on turn 40. Across the fifteen human award decisions with equal-length alternatives, the model ranked the human edge uniquely first seven times. [Human roads and observed settlements](roads/human-roads.json)

On fresh board 811303062 the revised policy chose road 32 for site 26. All 32 projected dice sequences funded it within five own turns. Both players instead built neighboring settlement 27 on turn 37, closing 26 themselves. Both lost Longest Road on turn 42. Stock, which had chosen road 13, reclaimed the award and won with ten. The other branch finished with eight. The funding estimate missed v8’s preference for the neighboring settlement and the eventual cost of losing the award. [Independent road outcomes and subsequent builds](roads/funding-independent-games.jsonl.gz)

The revised road alone also faced four new futures at each of its first four changed independent decisions. It reached its intended site four times to stock’s zero. Both won eight of the sixteen continuations, with four stock losses rescued and four stock wins given up. The two cases that reached new sites went different ways. On 811303033 it reached site 48 twice and gained a win overall. On 811303045 it reached site 50 twice and lost a win overall. [Independent road continuations](roads/funding-forks.jsonl.gz)

**Remembering the site changed little.** Two players took the same award edge. One also passed its exact target and remaining roads to v8’s settlement planner. On the first four changed independent positions, every later action and offer matched across twelve paired continuations. Neither player reached a named site on the four original runs. Both reached one on two alternate runs. On the two earlier known boards the handoff changed one of six continuations: v8 built its intended settlement 25 instead of 24, and both branches won. [Planning handoff, actual sites reached and winners](followthrough/README.md)

One independent board pinpoints why. On turn 58 of 811303033 the player could afford road 65 and its remembered settlement 48 in the same turn. It traded four brick for wheat and bought city 19 instead. The funded city purchase took precedence. After the city brought v8 to seven points, the destination rule could only redirect play to a settlement that was already connected. The player remembered 48 until the game ended. When we forced the road and settlement that turn, both branches reached seven immediately. The city branch won on turn 86. The settlement branch lost with nine on turn 80. Each won once on two additional matched futures. [Decision trace](followthrough/trace-site.json) · [City versus exact settlement](followthrough/city-or-site.json)

**Choosing fewer cards can save an exchange.** In STAC league game `s2-league3-game5`, the human called wheat with Monopoly and settled vertex 37 on the next recorded move. Stock called brick. In the model all 24 brick scenarios needed a 4:1 trade before settling. The two wheat paid directly, and the actor preferred wheat even though it expected five brick. It projected settlement 7 and its next-turn model omitted the development purchase the human actually made. [Human decisions and projected purchases](monopoly/human.json)

In 23 archived games selected because stock had a legal late Monopoly, the new player changed four declarations, each time choosing a smaller expected payout. Stock won eight games and the new player won seven. On board 999342228, seven of the 24 possible hands yielded five brick, enough to trade four for wood and spend the fifth on settlement 9. The player actually received four and passed. Stock took wheat and traded for wood. Both settled vertex 9 on turn 56. Only the wheat branch reached ten, on turn 84. On a different board three ore did finance the projected city immediately, and the player still lost. [Archived comparisons](monopoly/archive-summary.json) · [Full-game loss case](monopoly/loss-case.json)

From three of the changed Monopoly positions, the payout policy won four of nine additional matched continuations, stock three. Both won all three new continuations on the board where the brick call had originally cost the game. Counting those related continuations as nine fresh boards would overstate the evidence. [Alternate continuations](monopoly/suffixes.json)

**A steal can decide the game through one card.** On the earlier board 811210084, the next rival held two wood, two sheep and one wheat. On the recorded roll, taking either wood or wheat prevented the winning development purchase. Stock took the only wheat. Both new defenders kept that move and won, yet assigned that rival zero finish probability under either victim choice. Getting the move right here leaves the forecast error unresolved. [Native diagnosis and public forecasts](robber/README.md)

## Checking the model inputs independently

Across 64 further stock games, the agent estimated 715 possible steals at 253 late robber decisions before the referee revealed the hands. A theft could prevent an otherwise affordable development purchase in 81 of the 715 victim choices. Enumerating stolen types reduced mean absolute error for the disruption probability from 3.55 to 3.18 percentage points compared with sampling one theft per possible hand. Changing the weights of the hands left that error at 3.18. The two weightings changed which victims were predicted best in only 2 of 253 menus. On 327 uncertain hands, always predicting zero disruption had lower absolute error than either estimator. These calculations isolate immediate buying power. A rival can still gain resources, buy something else, or win before the focal seat acts again. [Conditional resource and victim-ranking checks](affordability/README.md)

On the same games, 43 legal Monopoly turns supplied 215 possible declarations. The Monopoly actor's sampler had an average payout error of 0.106 cards, compared with 0.122 for the equally weighted hand estimates. In the historical human corpus, observable bounds already pinned down the declared resource's quantity on four of six held-out Monopoly plays. On 101 held-out human steals the tracker gave a five-class Brier error of 0.589 against 0.597 when treating bounded hands equally. The seven-game interval for that difference included zero. A head-to-head tournament-human win rate remains unmeasured. [Simulated payout checks](affordability/README.md) · [Human replay results and coverage](human/README.md)

## Next experiment

Test the road's continuation from the moment the wood and brick are spent. Pair each plausible edge with the next settlement or city the ordinary player would actually buy, including a neighboring site that would close the proposed destination. Let opponents compete for Longest Road and record whether the player can regain it. At each changed decision, compare the exact site reached, the award holder through the next two scoring turns and the eventual winner. The human who settled vertex 50 supplies a positive example. The independent loss at vertex 26 tests whether the planner can abandon an attractive site for a better route to ten. [Human road decisions](roads/human-roads.json) · [Independent outcomes](roads/funding-independent-summary.json)

For Monopoly, carry forward leftover resources and the purchases available after a missed payout threshold. For robber choices, simulate the next rival’s roll and ordinary spending policy, then score the forecast against the actual purchase and winner. Both tests can reuse the archived decisions and matched continuations, followed by new boards if they change choices profitably. [Purchase forecasts and observed delivery](monopoly/delivery.json) · [Defensive forecast misses](robber/README.md)

## Reproduction

From the repository root, these commands rerun the comparisons or verify their published outcomes. The runner creates a temporary local checkout of `262e7104`, copies the experimental players and frozen manifests into it, and runs the studies in parallel. This uses the project's installed Python environment and fixes the stock implementation even if other local work is in progress. The `run` mode writes reproduced journals and summaries back to this directory after successful execution. [Parallel runner](parallel.py) · [Board and score audit](audit.py)

```sh
.venv/bin/python docs/experiments/v8-tactical-decisions/parallel.py check
.venv/bin/python docs/experiments/v8-tactical-decisions/parallel.py run --jobs 3 --workers 2
.venv/bin/python docs/experiments/v8-tactical-decisions/parallel.py replay --studies roads monopoly robber
```

Use `--studies completed_funding` for the road variant that can change a completed commitment. The per-experiment reports give commands for the archived exact positions, repeated futures and human replay checks.
