# Does one more first-settlement candidate help?

The test separates adding a site from changing how the planner ranks its existing four. The original four already include a global maximum under the ordinary recipe score. Giving the unchanged scorer a fifth site could only tie. All comparisons used the same hard lineup, ordinary setup roads and return policy, seat-four grant-order rule, and immediate-win-guarded midgame. [Frozen primary protocol](protocol.json)

## Main pilot

Each of 32 fresh random boards was played from all four seats against rotating heuristic, ore–wheat–sheep and port opponents. Each arm had 128 assignments with matched board, seat, lineup, rolls, steals and starting development deck. Equal complete setups shared one continuation, yielding 157 distinct full games for 512 arm outcomes. An excluded two-board smoke covered the four seats and checked independent identical replays. [Manifest](fresh/manifest.json) · [Board-level analysis](fresh/analysis.json)

| First-settlement policy | Wins / 128 | Extra site selected | First spend, mean rolls capped at 32 | First point build by 32 | Second point build by 64 | Placement ms, median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Incumbent recipe, four | 44 | — | 4.91 | 84 | 91 | 117 / 223 |
| Funded-fallback scorer, same four | 51 | — | 5.48 | 85 | 94 | 153 / 270 |
| Same scorer + next ordinary recipe site | 51 | 10 | 5.51 | 85 | 95 | 158 / 284 |
| Same scorer + best funded fallback site | 52 | 2 | 5.48 | 85 | 93 | 481 / 900 |

The targeted fifth versus the same four gained one win and lost none, **+0.78 percentage points** (95% whole-board bootstrap interval 0 to +2.34). Just two choices differed. The ordinary fifth gained two and lost two. Reranking the original four gained nine and lost two versus incumbent recipe, **+5.47 points** (+0.78 to +10.16). A point build is a new settlement or city upgrade; a first spend also includes a road or development purchase. Roll counts include all players after setup. Per-arm score times use the live recipe measurement or the shared preparation plus the measured cost of the candidate evaluations each policy requires, under six workers. They exclude the common raw proposal and the separate grant-order comparison.

**A changed game.** On board 198807024, seat three, both fifth-site rules added the wheat-5 / ore-4 / brick-3 site in place of ore-4 / brick-3 / wood-6. This was the targeted fifth's only extra win. Its nominated 2:1 brick port was settled on roll 91 and supplied no discounted exchange before the game ended. The other targeted switch was inland, on board 198807018 in seat two; both alternatives lost. [Paired decision and game record](fresh/cases/198807024-3.json)

**Why the targeted nominee rarely won its own ranking.** Twelve menus had an excluded site with a strictly better combined score than the existing four. The next-best recipe nominee recovered a combined maximum in nine of these menus, the fallback-only nominee in two. The latter nominated a port destination on 73/128 openings, versus 24/128 for the ordinary nominee. The targeted nominees trailed the incumbent by a median 5.77 recipe points, versus 2.34 points for ordinary nominees. The targeted fifth missed its prespecified confirmation gate. The reserved 64-board block was kept unused. [All-legal score coverage and gate](fresh/analysis.json)

## Independent test of the best combined fifth

Before looking at the primary win counts, I registered a follow-up contingent only on the public candidate scores. The primary panel met its trigger: there were 12 opportunities to improve the score, and the fallback nominee missed the combined maximum on ten. This follow-up offered the excluded site with the highest combined production-and-fallback score. Choosing among those five is equivalent to maximizing that score over the entire legal menu, so nomination entails a full search. It used its own excluded smoke and 32 previously unused boards, rotating all four seats (177 distinct full games). [Follow-up protocol](balanced-protocol.json) · [Paired results](balanced-fresh/summary.json)

| Independent panel | Wins / 128 | First point build by 32 | Second point build by 32 |
| --- | ---: | ---: | ---: |
| Incumbent recipe, four | 43 | 86 | 23 |
| Reranked four | 47 | 86 | 24 |
| Next ordinary recipe site added | 43 | 85 | 25 |
| Best combined outside site added | 41 | 85 | 24 |

The best outside site was selected 20 times and produced 19 distinct setup changes versus the reranked four. It gained zero paired wins and lost six, **−4.69 percentage points** (95% whole-board interval −9.38 to −1.56). Allowing all sites to compete increased use of the nominated harbor's discount to 15 games versus eight for the reranked four. These counts refer to each arm's own nominated destination. Placement latency rose from 248 to 814 ms median on this panel.

On board 198814015 in seat four, the combined scorer gave up 2.32 recipe points to nominate sheep-3 / wood-6 / wood-11. Reordering put it second for the grant. The 2:1 wood port survived and was built on roll 44. It supplied no discounted exchange before the game ended. The four-site scorer chose wheat-4 / brick-8 / sheep-3, reached its first two point builds on rolls 24 and 40, and won. The expanded search reached those milestones on rolls 28 and 44 and finished at five points. [Paired decision record](balanced-fresh/cases/198814015-4.json)

**Decision.** Keep the four-site candidate set. The same four sites scored for a funded fallback won 51–44 and 47–43 against incumbent recipe on the two random-board panels. Across 64 boards and 256 matched assignments, that was **98–87**, with 18 gains and seven losses, **+4.30 points** (descriptive 95% interval +0.39 to +8.59, resampling whole boards within each panel). The second panel's individual interval included zero (−3.13 to +10.16). Its primary question concerned the extra candidate, so the result supports retaining the four-site reranker as a challenger. The production policy keeps the incumbent recipe. [Common-control results by panel](shared-arms.json)

## Separate board-supply challenge

Only the board's public resource supply was used to choose these 16 further boards. Eight matched the wheat and ore ranges of the five published 2021 U.S. Nationals maps; eight had low wheat or low ore. All four seats played on every board (64 assignments per arm, 87 distinct full games). [Supply selection](freeze.py) · [Stratified results](stratified/analysis.json)

| Board supplies | Incumbent | Reranked four | Ordinary fifth | Targeted fifth |
| --- | ---: | ---: | ---: | ---: |
| Tournament wheat and ore range, 32 assignments | 7 | 10 | 11 | 10 |
| Scarce wheat or ore, 32 assignments | 11 | 10 | 11 | 10 |

The targeted fifth changed one decision in each group; both matched games ended in a loss for the focal player with either policy. The extra site's draw frequency and the third site's actual use matter when interpreting a zero observed difference.

## Did either fifth site recover the human opening?

The same four arms were played from six reconstructed decision histories on **two competitive boards**. Each history used the public draft up to the focal player's first settlement, three opponent rotations and two shared chance tapes (six assignments per policy). Opponents chose freely after the fork. These were 72 distinct simulated full games across 36 matched assignments. The two Brazilian histories reflect uncertainty about the same preceding pick. [Exact menus and all results](tournament/coverage.json) · [Brazilian final](https://catanvanguard.substack.com/p/i-did-it-again-the-journey-to-my) · [Division 1 replay](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N)

* In Brazil, neither fifth-site rule admitted Felipe's 9 wheat / 4 sheep / 10 wood under either possible prefix. The combined scorer ranked it ninth or seventh. From that site the common road policy takes edge 42, while Felipe used edge 29 toward two 3:1 ports. This experiment could score only the road the planner would actually take. On one prefix both fifth-site rules changed the chosen first site and won three of six futures versus four for the reranked original four. On the other, all three reranked arms made the same selection.
* In Division 1, the four-site list already included two of the four humans' nominal first sites. The ordinary fifth recovered TheSun's 8 ore / 3 brick / 4 wood as a candidate; it still lost the internal ranking. The targeted fifth recovered neither missing site. NoisePond's first site already appeared in the four, but all policies preferred a different site. The common road from NoisePond's intersection went inland, where the two targets were eventually settled by other players in the human game. At seat four, the incumbent actually placed shaun95's port site first after the retained reordering; that physical first action differs from the nominal first-site ranking.

## What the scorer can see

Each possible first settlement gets the road the current planner would actually place. A public snake-draft model samples 32 completed setups. Opponent picks favor production and complementary pairs. The focal return uses recipe-like production, grants, early affordability, ports and frontier value. For sites one more road away, a separate set of 32 joint dice sequences estimates whether the pair can pay for one road plus one settlement by roll 16. Paying that price consumes the resources, including any required maritime exchanges at existing rates. The harbor bonus counts cases where, after eight more rolls, the new harbor makes at least one further city, development card or road-plus-settlement affordable compared with the same residual hand without the discount. Early spending, the robber, discards and domestic offers are outside this affordability model. Full games include normal spending, robber moves and discards and use the project's no-domestic-offers setting. [Scorer](fallback.py)

The original four compete under recipe score plus expected funded-destination value. The two trial nominees maximize ordinary recipe or destination value respectively among the remaining legal options. All five-way ties favor the original four. Forecast values use player-visible data and fixed independent simulation noise. The implementation matched all 386 tested post-settlement engine observations on development boards, all 4,000 enumerated affordability checks, and all live nominal first roads selected in the main panel. The opt-in full recipe ranking preserved the exact old four and every feature and score checked on 655 legal actions. [Road and economy parity](forecast-parity.json) · [Recipe parity](slate-parity.json)

Seat four always reordered its selected physical pair and attached roads for the preferred starting grant, in every arm. The fallback forecast predicted the actual physical return site on all 32 main-panel boards but priced the grant from nominal placement order; the order rule subsequently changed that grant on 17. Holding the sites, road and model dice fixed, using the grant actually collected raised modeled affordability of the full expansion by roll 16 from 58.7% to 62.8%. That is a grant diagnostic on selected pairs, separate from the game outcomes. [Seat-four audit](seat4-grants.json)

[Reproduction instructions](REPRODUCE.md)
