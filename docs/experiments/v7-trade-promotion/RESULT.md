# Make learned domestic trading the v7 default

**Use the original learned price and recipient scorer in the default four-player planner.** It won **559/1,536** games versus **449/1,536** for protected v7 on the primary confirmation and **373/1,024** versus **309/1,024** on the independent recipient-study boards. Across the two panels, the gains were **+7.16** and **+6.25 percentage points**. Both new challengers remain experimental. [Registered decision](final-verdict.json) · [Default implementation](../../../src/colonist_rl/planner/policy.py)

## Fresh full-game results

The first confirmation compared three policies on 384 fresh boards with all four focal seats. Each policy played 1,536 games. Intervals in these tables are simultaneous 95% whole-board intervals within each experiment.

| Pricing comparison | Wins | Win-rate change | Simultaneous interval |
| --- | ---: | ---: | ---: |
| Learned prices vs. protected v7 | 559 vs. 449 | +7.16 pp | +3.84 to +10.55 |
| Destination-aware vs. protected v7 | 554 vs. 449 | +6.84 pp | +3.52 to +10.22 |
| Destination-aware vs. learned prices | 554 vs. 559 | −0.33 pp | −1.95 to +1.30 |

Learned pricing won 266 assignments that protected v7 lost and lost 156 that protected v7 won. The gain was +9.51 points against three full v7 planners and +4.82 points against the mixed pool. The median first paid purchase moved from table turn 11 to turn 9. Across all accepted fallback offers, 1,910 led directly to a development card and 1,308 to a road. Median / p95 proposal latency was 0.27 / 12.29 ms for protected v7, 0.72 / 17.49 ms for learned pricing and 1.07 / 22.38 ms for destination pricing under concurrent game load. [Seat and lineup results, trade totals, purchase timing and latency](analysis/confirmation.json) · [Independent reconstruction](analysis/confirmation-verification.json)

On board 199203000, seat three traded a wood for a brick at turn 8, immediately built the road on its planned route, and settled vertex 12 on turn 12. Protected v7 passed at turn 8 and reached that vertex on turn 44. The focal seat won both games. Destination-aware pricing did finance more planned connector roads across the panel, 490 versus 398, but it finished with five fewer wins than the simpler learned price. [Changed decision and both continuations](analysis/confirmation-learned_minus_default-decision.json) · [Destination comparison](analysis/confirmation-candidate_minus_learned-decision.json)

## Does a more willing recipient help win?

The second experiment compared the same learned resource prices with different recipient choices. Across 256 additional boards and all four seats, the new policy won 383 of 1,024 games, the original learned policy won 373, and protected v7 won 309.

| Comparison | Win-rate change | Paired 95% interval | Simultaneous 95% interval |
| --- | ---: | ---: | ---: |
| New recipient vs. protected v7 | +7.23 pp | +3.81 to +10.55 | +3.32 to +11.04 |
| New recipient vs. original learned | +0.98 pp | −1.46 to +3.42 | −1.76 to +3.81 |
| Original learned vs. protected v7, descriptive replication | +6.25 pp | +3.22 to +9.28 | — |

The new recipient policy needed at least two additional win-rate points over the original learned policy and a positive simultaneous lower bound. It won 86 assignments that the original learned policy lost and lost 76 that the original won. The remaining uncertainty includes a useful improvement, but the observed gain missed both requirements. [Full comparison](partner-evaluation/README.md) · [Replication](partner-evaluation/confirmation/secondary-results.json)

Of 633 games where the first changed decision sent identical terms to different people, the new recipient alone accepted in 480 and the old recipient alone accepted in 15. Both accepted in 69 and both refused in 69. The focal player bought something that turn in 447 new-policy branches versus 64 original-policy branches. Its median first paid purchase moved from table turn 9 to turn 8. More trades and earlier spending were much easier to demonstrate than more wins. On board 199207000, seat two offered one brick for one wood. The original recipient refused, while the new recipient accepted, allowing the proposer to build road 51. The proposer won the new branch and seat one won the original branch. Both continued making their own decisions after the split. [Actual decisions and replies](partner-evaluation/confirmation/first-reroute.json) · [Purchase counts and latency](partner-evaluation/confirmation/summary.json)

## When all three rivals adopt learned pricing

On 96 further boards, both focal policies faced three opponents already using learned pricing. The learned focal player won **92/384** against **85/384** for protected pricing, **+1.82 points** with a 95% paired interval of **−2.86 to +6.51**. The lower bound cleared the prespecified −4-point deployment limit. The data allow both a modest disadvantage and an advantage at an all-learned table. The recipient variant failed its earlier promotion rule, so its all-adopter check did not trigger. [Deployment results](adoption/summary.json) · [Independent counts and native replays](adoption/independent-verification.json)

## What changed at a decision

Protected v7 first prices a city or connected settlement and checks whether the proposer can already win this turn. Learned pricing adds a possible offer for a card that unlocks a road or development-card purchase. The original price ranking came from recorded STAC league decisions. The destination variant reranks these extra offers by the estimated time to fund the planner’s named settlement. The recipient variant keeps the exact resource exchange and uses a public estimate of willingness to choose whom to ask. It switches only for a predicted acceptance improvement of at least ten percentage points. All four policies use v7 for ordinary actions. [Price rule](candidate/README.md) · [Recipient rule](partner/README.md)

In development the destination rule forecast an average gain of 0.79 own turns on the 25 positions where it changed the price. With actual responses and subsequent play, the capped wait to occupy the named vertex fell by 0.08 turns. Pricing how fast a site could be funded after hypothetical acceptance misses what the other side will do and how the proposer will spend the cards. [Position-level forecasts and purchases](candidate/development-mechanism.json)

The recipient model was fitted on 231 actual offer positions from 48 simulator boards. Every safe rival faced the same offer from a copy of the original referee state. On 76 offers from 16 other boards, the original recipient accepted 36 times and the new choice accepted 52, a gain of 21.05 percentage points [95% whole-board interval +13.41 to +29.23]. A one-feature rule using the share of plausible hands willing to pay also reached 52. Plausible recipient hands explain the acceptance gain in these opponents. [Held-out validation and simple controls](partner/README.md)

## What the human replays establish

Across seven previously held-out STAC games, protected v7 sent 95 offers in 436 first proposal opportunities. Learned pricing sent 207, matched the terms of five of 18 recorded directed offers and matched both terms and recipient on three. Destination pricing matched the same five prices. Changing the recipient altered 19 of 436 decisions and preserved the three exact historical matches. These logs contain no reply or winner for an offer the human never sent. [Price comparisons](human-summary.json) · [Recipient comparisons](human-partner.json)

Only 17 recorded human offers had both comparable terms and a linked voluntary response. Sixteen were accepted. The recipient model’s Brier score was 0.132, compared with 0.063 for a simple availability estimate (lower is better). One human accepted brick for wheat when the model assigned acceptance a 2.7% chance. This is direct evidence that its probability estimates can be wrong against people. The game results describe the simulated opponent pools. [Linked human offers and observed replies](human-partner.json)

## How the games were paired

Each comparison started from a physically frozen board with the focal seat, deck, turn-indexed dice, indexed steals and clockwise opponents matched. Half the boards used three full v7 planners and half used one full v7 planner with the ore–wheat–sheep and port specialists. Each new trial replayed all four seats. A live recipient resolved each legal offer using its own hand. Every game ended in a verified winner. Confidence intervals resample entire four-seat boards 20,000 times. The 384-board pricing family and the independent 256-board recipient family each use simultaneous intervals for their own comparisons. The 96-board adoption check asks how the focal policy performs when all three rivals already use the proposed new default. [Primary protocol](PROTOCOL.md) · [Recipient protocol](partner-evaluation/PROTOCOL.md) · [Reproduction](REPRODUCE.md)

## Using the selected policy

`PlannerPolicy()` uses learned pricing for standard v7. `PlannerPolicy(learned_trades=False)` restores protected prices. The explicit `LearnedTradePlanner` remains available for older planner presets. The simulator's `--no-planner-trades` flag disables the focal player's outgoing proposals. The same-turn win guard can withhold a trade even when a road or development purchase would be affordable afterward. [Planner trading](../../trades.md#priced-planner-offers)

The default constructor and the protected-price option reproduced the archived actions, offers, replies and winners on the fixed smoke, confirmation and adoption replays. The release check also compares package source against the wheel and exercises the ordinary CLI and robot worker outside the repository. The clean source export regenerated the primary results and rebuilt the recipient training and validation labels from the simulator. [Source replays](release/confirmation.json) · [Wheel and CLI](release/wheel.json) · [Clean primary export](release/primary-clean-export.json) · [Clean deployment export](adoption/clean-verification.json) · [Clean recipient export](release/final-clean-export.json) · [Reproduction guide](REPRODUCE.md)

All 45 focused tests passed. The released source and original v7 baseline each had 2,209 full-suite tests pass, four skipped, and the same six failures. One fixture expects an older native-player file digest and five public-fact replay tests expect an older Catanatron revision. The simulation verified the corrected engine pin before collection. [Test results and affected fixtures](release/test-suite.json)
