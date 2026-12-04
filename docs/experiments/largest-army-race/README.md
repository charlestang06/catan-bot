# Does pricing the race for Largest Army improve purchases?

## Current experimental planner

Use `from tools.army_race_planner import ArmyRacePlanner` for new games. When a blind Knight could affect Army, the planner plays both purchases in 32 paired worlds sampled from the player's observation. Each branch gets four subsequent own turns with ordinary v8 spending. The card branch earns the exact settlement only when the player builds at that vertex. A city, another settlement, a blocked site or an earlier finish can change the price of buying the card. During a game the focal player carries its destination and funding memory into both branches. [Planner implementation](../../../tools/army_race_planner.py)

The `site_by_own_turn` field gives the cumulative chance of building at the named vertex by the end of the purchase turn and each of the next four own turns. Both branches face three v8 opponents. The estimate counts only simulated Knight draws and enters the blind purchase price weighted by the chance of drawing that card.

Across the original six positions and 22 recorded Knight draws, the four-turn recovery forecast fell from 92.3% to 69.6%. V8 built the exact site on 13 draws (59.1%). The Brier score improved from 0.363 to 0.304. Vertex 44 still shows the limits of the estimate. None of the 32 sampled Knight worlds recovered 44, while one of the three recorded Knight draws did. On the 48 paired continuations covering all card faces, the earlier and revised purchase choices each won 22 games. [Recorded positions and outcomes](positions/README.md) · [Exact-site regression](../../../tests/test_army_race_planner.py)

On 25 additional recorded Knight draws at vertices 36 and 39, v8 reached the exact site 17 times (68%). The original forecast averaged 95.9% across those draws and the revised forecast averaged 78.9%. Mean squared probability error (Brier score) fell from 0.294 to 0.228. [Additional paired futures](depth/extra.jsonl.gz)

This command prices a saved player observation from the repository root. The observation omits earlier planning memory. If fresh v8 would choose another move, the standalone forecast replays the root with the supplied vertex as its remembered destination. V8 can still switch sites later.

```sh
.venv/bin/python -m tools.army_race_planner --observation docs/experiments/waiting-cost-pricer/extended/horizon/vertex-32.json --site 32
```

The historical tournament, arena and position results below used the [original frozen planner](candidate.py).

## Original experiment

**Keep stock v8 as the default and the four-turn Army rule experimental.** I ran all three policies on 128 fresh boards. The Army rule won **44**, the released waiting-cost pricer won **44**, and stock v8 won **42**. Both experimental policies turned the same two stock losses into wins. Both of those first purchases drew a hidden victory point. The Army rule's two new decisions changed who won one game between opponents, and changed the focal player's win status zero times. [Independent full games](arena/README.md)

| From the normal draft | Matched boards | Stock v8 wins | Released pricer wins | Army rule wins |
| --- | ---: | ---: | ---: | ---: |
| Three v8 opponents | 64 | 20 | 21 | 21 |
| V8 and two specialist opponents | 64 | 22 | 23 | 23 |
| **All boards** | **128** | **42** | **44** | **44** |

The Army rule gained **+1.56 percentage points** over stock (95% paired board interval **0.00 to +3.91**, exact paired p = 0.50). It missed the prespecified +2-point improvement and positive lower bound. The release pricer bought five cards in the 56 games that reached a qualifying purchase. The Army rule ran its extra forecast in 11 of those 56 and bought three cards, all purchases the released rule also made. Among those 56 games, seven focal players held Army at the finish with either purchasing rule, against six for stock. [Every action change, field estimates and scores](arena/README.md)

On board 998612023, the Army rule settled vertex 36 on turn 57. The released pricer drew a Knight, claimed Army and settled the same vertex on turn 61, built a city on turn 73 and lost Army on turn 74. Buying finished at seven points, settling at four. A rival won both. On board 998612102, the Army rule also declined a Knight draw, but another player won before that Knight could be played. One veto passed up a temporary two-point award, the other faced a real deadline. [Full-game decision traces](arena/README.md)

## The decision being tested

The test begins when released v8 has picked an exact legal settlement, a blind development card is also affordable, and the hand cannot fund both. Stock settles. The released pricer compares the points and production of the two purchase orders over two subsequent own turns. The experiment gives the Knight draw a longer forecast when it could put the focal player in contention for Army. All three policies return to stock v8 after the choice. [Release that motivated this test](../waiting-cost-pricer/extended/README.md) · [Prospective protocol](PROTOCOL.md)

## What the new policy sees

The player knows its own held and played Knights, the public Army holder, each rival's played Knights and number of hidden development cards, and all buildings and ports. It evaluates a hypothetical Knight before the blind purchase, weighted by the public probability of drawing one. On 32 common scenarios it compares buying now, settling then buying, and settling then saving for a city. It tracks who can first take Army, whether a rival can retake it, the exact settlement, a subsequent city, and whether any player reaches ten within four more own turns. A rival who ties the incumbent's played Knights leaves Army with the incumbent. A fresh Knight becomes playable on a later turn. [Candidate method and limits](CANDIDATE.md)

The frozen source uses a simplified rival purchase model and fixed production after city upgrades. The player's real future choices in the game are made by stock v8 and can diverge from those hypothetical continuations. On 31 earlier position observations, the additional median cost was **30.4 ms of process CPU** on the ten positions that needed the race calculation and **0.25 ms** on the other 21. [Latency and two fully worked quotes](latency/README.md)

## What happened from an actual purchase position

A separate sample of 128 fresh boards produced 54 eligible menus, including two where the new and released rules disagreed. We replayed **28 positions** with both purchases on eight matched futures each, for 448 completed continuations. In the eight positions where the focal player had already played at least two Knights, the purchases traded an earlier Army for a slower city. [Position selection, paired outcomes and uncertainties](positions/README.md)

| At least two played Knights, 64 matched futures | Buy a card | Settle now |
| --- | ---: | ---: |
| Claimed Army within four subsequent own turns | 15 | 3 |
| Still held Army at game end | 26 | 15 |
| Built a city within four subsequent own turns | 21 | 38 |
| **Won** | **24** | **24** |

Across all 28 sampled positions, buying indiscriminately won **61/224**, versus **63/224** for immediate settlement. Following the Army rule's actual recommendations gave an estimated **+0.098 percentage points** over stock across all 128 starts (95% interval **−0.195 to +0.391** when resampling futures within the fixed positions). The two rules' different choices produced zero focal win flips on the original eight futures per disagreement. [All position-level estimates](positions/summary.json)

We then took **both** disagreements to 32 paired futures apiece. On turn 62 at vertex 39, the focal player had five points and three played Knights, and a seven-point rival held Army. Buying the card took Army within four own turns **23/32** times, versus **8/32** for settling. A rival finished within that horizon **2/32** times after buying versus **11/32** after settling. The blind purchase won **24/32 versus 20/32** (+12.5 percentage points, fixed-position 95% interval **−6.25 to +31.25**). On the other board, vertex 36, the Army rule settled and won **2/32**, versus **3/32** for buying. Across the two positions the new rule won **26/64** versus **23/64** (+4.69 points, interval **−6.25 to +15.63**). They represent two of 128 new starts. With that observed frequency, the depth estimate corresponds to about **+0.07 percentage points** over the released pricer across the position-screen starts. [Original and extra futures, card faces and timing](depth/README.md)

The forecast itself can be checked on the 22 futures across six evaluated positions where the blind buy actually drew a Knight. By the fourth subsequent own turn it projected **79%** Army ownership and observed **77% (17/22)**, but it projected a city **59%** of the time and saw one **27% (6/22)**. It projected recovering the exact settlement **92%** of the time and observed **59% (13/22)**. It assigned zero probability to a focal finish within that horizon, while the actual agent won four times. On this sample the economic continuation and finish model missed outcomes even when the Army forecast was close on average. [Conditional forecasts and native outcomes](positions/README.md)

One matched future shows why a direct takeover can still be worth considering. At vertex 39, the agent drew a Knight on turn 62, took Army from the seven-point leader and settled vertex 39 on turn 66, then upgraded that same site and won on turn 78. Settling immediately on turn 62 let the incumbent keep Army and win on turn 76. The focal player ended on seven. [Same position, both move sequences](depth/README.md)

## What humans did

Across 105 championship games, a player who played their second Knight eventually claimed Army **79/102** times if every rival had played fewer than two, against **28/118** with a rival already at two or more. Giving a forecast that public rival information reduced held-out Brier score for claiming Army within four own turns from **0.2107 to 0.1931**. Each game was predicted from the other 104. Forty-six players took Army and held it until another player won. Knowing the award race helped predict possession. The purchase decision also needs to account for cities, production and the remaining race to ten. [Championship timelines, predictions and methods](tournament/README.md)

In the specific brick-port replay, the eventual winner and the harbor player had both played two Knights by turn 33. The winner built a city on turn 34, took Army and built another city on turn 50, then won with a fourth city on turn 62. That is five of the winner's own turns between Knights two and three. [Brick-port timeline](tournament/brick-port.png)

I replayed the recorded draft on 32 new chance sequences with all three policies. Each won **9/32**, reached the brick port **25/32**, claimed Army **6/32** and still held it at the finish **5/32**. All three played identical continuations. On nine occasions the exact port directly competed with buying a development card, and both experimental policies kept the port. [Championship draft experiment](championship/README.md)

## Earlier paired positions

On the 99 previously studied decisions with eight paired futures each, the Army rule won **304/792**, the released pricer **305/792**, and settling **307/792**. On seven later positions chosen because the released pricer bought a card, the new rule kept only two buys. It won **42/112**, compared with **47/112** for the released pricer and **43/112** for settling. These are position-level archival checks on decisions that informed the experiment. [Archived positions, scores and cases](archive/README.md)

The two rules disagreed on six of the 177 eligible positions across that later historical panel. On **16 new futures per disagreement**, the Army rule won **37/96** against **35/96** for the released pricer. Its choices claimed Army within four own turns less often (23 versus 47), and built a city more often (60 versus 37). The win difference was uncertain (95% across-position interval **−13.54 to +14.58 percentage points**). At vertex 23 the focal player had three points to a rival's eight. Buying took Army **11/16** times against **1/16** for settling, but both actions lost **all 16 games**. [Disagreement replays](archive/README.md)

## What to carry forward

The follow-up now plays the purchases through native four-seat wins and compares commitments to named cities and settlements after an actual claim. It also recounts the next purchases and winning seats from all 17 championship transfers. [Purchase continuations and post-award study](../army-purchase-continuations/README.md)

Use the public Knight race when identifying candidate plans and threats. For the actual purchase, the next test should value **which seat can reach ten after the transfer**. Compare the best follow-on city or settlement after buying, after settling immediately, and after the leading rival loses two points. Include the third and fourth seats, all five possible card faces, and the ordinary planner's actual continuation. Evaluate changes in the focal win probability on held-out positions, then on all scheduled boards. This directly tests the weak link in this experiment, where improving the odds of an Army claim often left a rival able to finish first. [Observed championship races](tournament/README.md) · [Game-level outcomes](arena/README.md)

To cross-check the reported endpoints from the journals, run `.venv/bin/python docs/experiments/largest-army-race/verify.py` from the repository root. Each experiment directory includes its collection and replay commands.
