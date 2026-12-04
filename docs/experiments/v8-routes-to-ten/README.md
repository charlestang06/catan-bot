# Playing toward ten and defending the remaining turns

**Keep v8 as the tournament baseline.** Across 608 distinct new boards the strongest midgame result failed its independent repeat, and deeper planning through ten left the overall win count level. The clearest opportunities are more specific. One decision between roads that claimed the same award changed which settlement v8 eventually reached. Three separate late-game losses had exact Year of Plenty sequences that won on the spot. [Road and settlement decisions](midgame/README.md) · [Winning card sequences](finish/README.md)

This study tests how a four-player v8 agent should finish its own turn, choose a midgame route, preserve its options after a seven, and respond when a rival might win. We also tested whether the time left in the game can be estimated from human and simulated positions. All fresh full-game comparisons start with release v8 from revision `1b6089fc`. Opponents in the peer field are three v8 agents. The mixed field includes v8, an ore/wheat/sheep specialist and a port specialist. Each field rotates the focal player equally across all four seats. An alternative receives the same board, shuffled deck, and turn-indexed dice and steals as its control. A change to a winner counts as a focal gain or loss only if the focal player was one of the two winners. [Performance of the release and the previous six alternatives](../v8-strategic-continuations/README.md)

Stock won 74/304 (24.3%) against three v8 peers and 111/304 (36.5%) against the mixed field on the new boards. On the earlier 512-board benchmark it won 62/256 (24.2%) against peers and 100/256 (39.1%) against the same mix of specialists. V8 has a reproducible advantage in this particular mixed field. The replay analyses below measure decisions by human players. These experiments provide no head-to-head estimate against tournament humans. [New full-game scoreboard](primary-scoreboard.json) · [Earlier benchmark](../v8-strategic-continuations/README.md)

## Fresh full-game comparisons

Each row reports wins by the seat whose policy changed. Rows within a panel share boards. Together the five primary panels cover 352 distinct physical layouts. The positive result for the earlier two-point policy comes from four reversed games, all in its favor. The exact one-sided probability of four out of four reversals favoring one player under equal odds is 0.0625. The separate replication measures how well that result travels to new boards. [Independently recomputed scoreboard](primary-scoreboard.json)

| Decision | Boards | Stock wins | Candidate wins | Action histories changed | Focal wins gained / lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exact Year of Plenty finish | 96 | 32 | 32 | 0 | 0 / 0 |
| Add Knight and Monopoly finishes | Same 96 | 32 | 32 | 0 | 0 / 0 |
| Earlier planner for the next two points | 80 | 20 | 24 | 14 | 4 / 0 |
| Value the position after those two points | Same 80 | 20 | 20 | 10 | 2 / 2 |
| Account for all rivals' port trades | 64 | 21 | 20 | 6 | 0 / 1 |
| Add rivals' previously held development cards | Same 64 | 21 | 20 | 7 | 0 / 1 |
| Keep alternative purchases available after discarding | 64 | 21 | 21 | 1 | 0 / 0 |
| Midgame route planner on the deadline panel | 48 | 21 | 21 | 5 | 0 / 0 |
| Require the route to reduce predicted rival win risk | Same 48 | 21 | 21 | 2 | 0 / 0 |

Three follow-ups used 256 further independent boards.

| Follow-up | Boards | Stock wins | Candidate wins | Focal wins gained / lost |
| --- | ---: | ---: | ---: | ---: |
| Repeat the earlier two-point planner | 96 | 28 | 28 | 1 / 1 |
| Measure frequency of the earlier Year of Plenty finish | 128 | 36 | 36 | 0 / 0 |
| Include a rival buying a hidden victory point | 32 | 6 | 6 | 0 / 0 |

The two-point policy changed 23 games in the replication. It gained one win against peers and lost one in the mixed field. The paired 95% interval was −3.13 to +3.13 percentage points. For the Year of Plenty rule, only eight of the 128 boards offered an eligible card turn. The rival draw rule changed four decisions, including one that delayed an opponent's win by eight turns. [Two-point replication](midgame/fast-replication-summary.json) · [Card frequency](finish/prior-frequency-summary.json) · [Rival draw follow-up](defense/draw-summary.json)

## What the whole-turn search could prove

The extended search found a natural winning line from seven points on archived board 999342274. It played a Knight for Largest Army, moved the robber without taking a card, then settled vertex 33 for ten. Stock won on the same turn by settling first. On another board the agent used Year of Plenty for wood and brick, placed road 40, exchanged four wheat for wood and placed road 41. That line took Longest Road and finished on turn 80. Stock won on 84. The earlier Year of Plenty rule already found it. Both alternatives also reproduced the earlier two-ore rescue. On the separate 96-board archive all three actors won 26, and on 96 fresh boards all won 32. The broader proof search adds legal winning sequences without a measured additional win over its predecessor. [Complete policy comparison, human menus and native replay](finish/README.md)

The deliberately selected nine-point stock losses revealed two more wins for the earlier Year of Plenty rule. On board 999342345 it took two brick, built a road, exchanged four wheat for wood and built the road that won on turn 74. That selection establishes the mechanism and cannot estimate the gain across ordinary games. [Near-loss cohort and simulator-replayed lines](finish/near-miss-summary.json) · [Original rescue](../v8-strategic-continuations/plenty/README.md)

## What the human games add

Of the 105 championship winning turns, seventeen included Monopoly before the last public score. Fifteen of those seventeen included a subsequent bank or port exchange before scoring. This motivates testing a card, exchange and build as a single sequence, and distinguishing a guaranteed pay-out from a probable one. [Tournament recount](finish/championship.json) · [Original championship replay](https://twosheep.io/replay/-NrpPa-bIkxIsZkWbC3W)

Starting from exactly four visible points, human players who gained their next two points directly from Longest Road did so in a median of one own turn. Those seats won 2 of 35 times. Board position, prior production, opponents' progress and the choices available to each player can differ between the groups. [Human routes and what happened after scoring](midgame/human-continuation.json)

## Who can finish before the plan pays off?

A forecast that estimates when a rival will win can give the player a deadline. On 128 held-out simulated games, rivals won within six subsequent own turns on 24.4% of the 2,069 end-turn observations. Learning that horizon directly produced an average forecast of 26.1%. Repeating the current single-turn danger produced 12.0%. The six-turn Brier score, which measures probability error, fell from 0.1463 to 0.0989. The associated policy experiment tests whether that extra accuracy helps when choosing between two actual midgame moves. [Forecasts and matched policy experiment](deadline/README.md)

On seven additional human boards, the spectator-only route model identified the winning rival in 20/21 imminent-win windows and the championship lookup in 21/21. These were seven endings seen from three perspectives. Across all 443 windows, the route model had lower probability error. The twelve-board human recalibration barely changed its odds. On these seven boards the bigger miss was at eight opposing points, where a rival won in 12/37 windows (32.4%) against an 18.3% forecast. The additional set contains one known league game, two practice games and four without linked wire logs. These results evaluate human decisions recorded in replays. A win rate for v8 against tournament humans remains unmeasured. [Calibration results, source checks and exclusions](threat/README.md)

## Decisions that changed a game

**The last resource can change a defensive decision.** On board 811210084, stock v8 had nine points and robbed the player who would act next. The experimental actor left that player alone. The rival rolled a four, played Road Building, placed two free roads, exchanged four wood for ore and bought a development card worth the winning point. In the stock branch the rival still made the 4:1 exchange but could not buy the card afterward. Adding a funded development draw raised that rival's forecast from zero to two winning worlds out of 24, under either steal. The actual choice still exposed the next player and cost v8 the game. Being able to name a winning line was insufficient to predict which victim would block it. [Matched defense replays](defense/README.md)

**An award plan can lose even when it works.** On the archived turn-40 choice at board 811220013, the midgame model identified better subsequent production after stock took a settlement (4.56 resources per own turn versus 3.44 after pursuing the award) and priced the rest of stock's route one turn faster. Earlier points still put the award ahead overall by 0.773 modeled turns, just enough to trigger the 0.75 threshold. Stock won the original game. Across four new paired futures from that exact decision, stock won three and the award policy won two. These repeats share one game state. [Named roads and settlements, costs and outcomes](midgame/README.md)

**A different discard can leave the same site affordable.** The discard policy chose a different hand on one of 64 fresh boards. Changing the amounts of wood and brick kept the same settlement affordable, and the focal player lost both games. On 16 archived positions where this decision was available, the adaptive policy won nine original games against stock's eleven, then 42/64 alternate continuations against 38/64 for stock. Those futures share sixteen roots, and the paired 95% difference spans −6.25 to +20.31 percentage points. On one original game, preserving settlement 42 let both challengers complete the purchase and cost the focal player a win. [Discard results and alternative futures](discard/README.md)

## Where the next experiment has leverage

1. **Choose the road that leaves a usable settlement when either road wins the same award.** On board 811260029, stock's edge 34 and the alternative edge 30 each gave the player Longest Road immediately and brought it to six points. From edge 30, ordinary v8 later settled vertex 24, built road 31 and settled vertex 26 for its eighth point. A Knight gave it Largest Army and ten on turn 72. From edge 34 it settled 24 earlier but never reached 26, and a rival won on turn 63. Only the original road choice was forced. V8 already prices named destinations on ordinary roads. Its award-preservation check accepts the first qualifying edge before comparing destinations. Count positions with two equal-cost, equal-award edges, then test reranking just those edges by ability to fund and retain a specific site. Measure acquisition and final wins together. In an earlier study, pursuing two available settlement sites increased the number of times v8 got both and reduced its wins. [Native edge comparison](midgame/award-edge-case.json) · [Stock choice](../../../src/colonist_rl/planner/destination_followthrough.py) · [Earlier site-selection experiment](../v8-expansion-choice/road-opportunities/forks/README.md)
2. **Price what Monopoly can buy at different payouts.** In 15/17 championship winning turns with Monopoly, the winner made a maritime exchange after playing the card. On eight recorded human menus with known legal declarations, none of the 40 resource choices yielded a supported immediate win even when the modeled payout was increased through its feasible range. Estimate the payout distribution from public hand evidence, then value the best funded purchase this turn and the position it leaves on the next. Preserve the three exact Year of Plenty rescues as regression cases. [Championship sequences and reconstructed human hands](finish/README.md)
3. **Measure which theft removes the rival's winning purchase.** At the missed development-card finish, the model gave the next rival the same 2/24 winning worlds under either steal. Enumerate each possible stolen resource within each public-compatible hand, weighted by the number of copies. Score separately whether the victim can still pay and whether its next card would win. On different legal targets, changing the robber tile can also alter production and later road placements. Another known loss required two paid roads and two exchanges. Evaluate both mechanisms on held-out decision positions before using the result to redirect a robber in full games. [Matched robber choices and complete game sequences](defense/README.md) · [Current forecast](defense/draw_model.py)

## Reading the measurements

The scoreboard pairs each alternative against stock on the same physical board, focal seat and lineup. It recomputes gained and lost wins from the final simulator scores. Confidence intervals resample boards within seat and lineup. When no winner flipped, an empirical bootstrap interval of zero reflects the absence of variation in this sample. The finisher's exact frequency intervals put a bound on the rate of rare changes. Repeated chance draws from one position count as one underlying board. The follow-up panels have separate layouts. The layout audit checked all 1,056 assigned layouts, including 448 unused reserve boards, against each other and 4,493 previously registered layouts. Run `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-routes-to-ten/audit.py check` to reproduce the board-level comparisons. [Schedules and independent verification](audit.py)
