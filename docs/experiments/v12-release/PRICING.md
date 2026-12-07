# Compact256 pricing experiments

The supplier review improved measured trading speed and card balance. Its win interval against native Compact256 includes both gains and losses. Native Compact256 remains the V12 release baseline. [Original V12 benchmark](README.md)

## V11 buying with a native supplier review

The earlier full crossover used Compact256 for physical moves and V11 posterior pricing for every trade decision. On its independent V11 boards, the crossover made 637 paid sales and lost 90 net cards on those sales. Native made 454 and lost four. The supplier-routing study kept the V11 buyer and tested two ways to change off-turn replies.

- **Native supplier.** Use Compact256 for every incoming offer.
- **Card-loss review.** Begin with V11's final reply, including any counteroffer. If a proposed exchange would pay out more cards than it receives, ask Compact256 and take its reply. Other replies follow V11. The native review can still accept a net card loss if its pricing favors the exchange.

Both variants retain the same native setup and move search and V11's trade-related Year of Plenty continuation. On four development boards, the review won 7/16. Native and full V11 pricing each won 6/16. The always-native supplier won 4/16. The registered selection rule advanced the review.

### Independent confirmation against V11

Each policy played all four seats on the same 16 fresh boards against three V11 posterior players. All 192 games resolved.

| Focal pricing | Wins | Mean place | Opening p95 | Ordinary p95 | Seller reply p95 | Bid through next move p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native Compact256 | 24/64 | 2.203 | 133.87 ms | 75.70 ms | 89.95 ms | 119.17 ms |
| Full V11 pricing | 23/64 | 2.234 | 128.49 ms | 82.34 ms | 1.74 ms | 87.33 ms |
| Card-loss review | 28/64 | 2.047 | 127.01 ms | 84.22 ms | 55.64 ms | 92.77 ms |

The review gained 15 wins and reversed 11 against native, a paired gain of **+6.25 percentage points** with a 95% whole-board interval of **−14.06 to +25.00** and exact two-sided p = 0.6514. Its mean-place difference was −0.156 [−0.531, +0.227]. Against full V11 pricing, it gained nine wins and reversed four, for +7.81 percentage points [−0.04, +15.63] and p = 0.1797.

The review met its 250 ms opening and 100 ms ordinary and bidding targets. Its cold startup p95 was 575.94 ms, compared with 602.15 ms for native and 579.47 ms for full V11 pricing. It also paid 260 incoming counters and sold on 248 of its own counters. Its win interval and exact test missed the registered superiority criteria. Two review games recorded one fallback each. On 62 healthy pairs, the review's lead over native was +4.84 percentage points [−14.29, +23.81]. Omitting games with routine patches as well leaves a 24–23 lead on 59 pairs, or +1.69 percentage points [−16.95, +20.97].

The review changed 382 of 442 replies referred to native. Its 522 paid sales gained 74 net cards. Full V11 pricing made 643 paid sales and lost 61 net cards, while native made 406 and lost six. Timings measure warm focal-policy work on the Apple M3. Bidding includes refused offers through the next move and excludes rival thinking time.

### Transfer pilots

| Other three players | Native | Full V11 pricing | Card-loss review | Review vs native (95% interval) | Review vs full pricing (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| V10 price ladder | 5/16 | 8/16 | 6/16 | +6.25 pp [−31.25, +25.00] | −12.50 pp [−37.50, +12.50] |
| V9 discard value | 9/16 | 8/16 | 7/16 | −12.50 pp [−56.25, +18.75] | −6.25 pp [−18.75, 0.00] |

Each pilot used four fresh boards and resolved all 48 games. Every paid trade settled at its original price. The review’s bidding p95 was 79.93 ms against V10 and 89.01 ms against V9. One full-pricing worker recorded a fallback against V10. All other pilot workers finished without a fallback or a replica patch.

## A V11 bid before ending the turn

The second study kept native buying, selling, deal selection, and physical moves. When native made no offer and planned to end its turn, it allowed V11 one chance to propose a price that would directly fund an otherwise unaffordable city or settlement. After payment, native still chose what to build. The experiment ran on four fresh boards against three V11 posterior opponents under the same public market rules.

All 32 games resolved. The rescue won **6/16** versus native's **7/16**, with zero gains and one reversal. The paired difference was −6.25 percentage points [−18.75, 0.00], and exact two-sided p was 1.0. Mean place was 2.406 for rescue and 2.281 for native. Both arms recorded a fallback in the same assignment. The 15 healthy pairs showed a −6.67 percentage-point difference [−18.75, 0.00]. Neither arm recorded a routine patch.

V11 checked 157 eligible positions, posted four bids, and saw all four close unpaid. The advancement gate required at least two completed rescue trades followed by a same-turn city or settlement, and at least as many wins as native. The study stopped at development. The reserved 12 confirmation boards remained unused.

| Focal policy | Opening p95 | Ordinary p95 | Seller reply p95 | Bid through next move p95 | Cold startup p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native Compact256 | 122.54 ms | 71.12 ms | 86.95 ms | 110.97 ms | 535.16 ms |
| Rescue bid | 121.85 ms | 70.51 ms | 84.80 ms | 111.18 ms | 475.24 ms |

## V11 review of native trades

Both variants keep Compact256 for bidding and physical moves. The buyer can pass on a counteroffer that native would pay when it costs more cards than the buyer gets and V11 would decline. It keeps payments that secure a finish, open a scoring move or newly fund a development card. The seller can decline a native acceptance when V11 also declines and every buyer hand consistent with public information gains more immediate scoring potential than the seller. It accounts for the buyer’s bank and port exchanges.

Each focal policy played all four seats against one native V12 and two V11 posterior opponents. Both seller variants advanced from the first 12 boards. Neither qualified on the next 16. The repeat required two extra wins against each release and at least six distinct turns with a verified seller refusal. The seller alone changed five turns and the combined player changed four.

| Focal policy | First 12 boards | Fresh 16 boards | Repeat bid through next move, p95 |
| --- | ---: | ---: | ---: |
| Native V12 | 14/48 | 19/64 | 127.3 ms |
| Posterior V11 | 15/48 | 12/64 | 12.7 ms |
| Buyer review | 14/48 | 20/64 | 128.9 ms |
| Seller review | 15/48 | 18/64 | 128.4 ms |
| Both reviews | 15/48 | 19/64 | 129.7 ms |

The combined player gained two wins and lost two against V12 on the repeat. Its paired win-rate difference was 0 percentage points (95% whole-board interval −6.25 to +6.25). The seller alone lost one win, a difference of −1.56 points (−4.69 to 0). Against V11 the differences were +10.94 points for the combined player (−3.13 to +23.44) and +9.38 for the seller (−4.69 to +23.44). All 560 games across the two screens finished. Seven game rows contained a fallback and four contained a replica patch. The strict repeat comparisons kept the same direction. [First screen and verifier](../v13-pricing/w6-screen-one.zip) · [Repeat games and verifier](../v13-pricing/w6-screen-two.zip)

Across nine mixed-table development stages on 112 boards, native V12 won 153/448 and V11 won 112/448. The paired gap was +9.15 percentage points (+4.02 to +14.29), with +8.10 points (+2.98 to +13.38) on 432 strict pairs without a patch. These intervals resample whole boards within each development stage. Native pricing remains the V12 baseline. [First 96 boards](../v13-pricing/w6-screen-one-supplements.zip) · [112-board results and regrade](../v13-pricing/w6-repeat-supplements.zip)

## When V11 pays a counteroffer native declines

This buyer asks V11 to review a counteroffer only when native would withdraw. It can pay the revised price if it receives at least as many cards as it gives, keeps its existing scoring and development options, and gives the seller no new immediate scoring build under any hand consistent with the public information. The rest of the player uses native V12.

All 192 games on the 12 fresh development boards resolved. Each focal player took all four seats against one native V12 and two V11s.

| Focal player | Wins in 48 assignments | Mean place | Bid through next move, p95 |
| --- | ---: | ---: | ---: |
| Native V12 | 21 | 2.156 | 123.51 ms |
| V11 posterior | 13 | 2.417 | 11.36 ms |
| Earlier counteroffer buyer veto | 20 | 2.177 | 125.48 ms |
| Buyer that can pay after native withdraws | 20 | 2.125 | 122.48 ms |

The buyer made 18 extra payments across 11 boards, giving 18 cards for 26. In the 16 assignments with an extra payment it won six to native’s seven. In the other 32 assignments their gameplay and native worker counts matched. Overall, it gained three wins and gave up four against native, for −2.08 percentage points (95% whole-board interval −12.50 to +8.33). Against V11 it gained 14 and gave up seven, for +14.58 points (−4.17 to +31.25). All 48 pairs per comparison passed the strict checks without patches. The buyer missed the registered minimum of tying native and stopped at this screen. [Matched outcomes and grader](../v13-pricing/w7-screen-one.zip) · [First payments and paired counts](../v13-pricing/w7-first-paid-screen-one.json)

Across all ten mixed-table development stages, native V12 won 174/496 (35.08%) and V11 won 125/496 (25.20%). That is a +9.88-point difference on 124 boards, with a 95% interval of +5.04 to +14.72 when resampling whole boards within each stage. On 480 strict pairs without replica patches the difference was +8.96 points (+3.97 to +13.89). [124-board comparison and regrade](../v13-pricing/pooled-release-through-w7.zip)

A separate CPU study checked whether Compact256’s value model could select between the native and V11 choices at a disputed price. Sending one position per request gave stable values on all 154 recorded disagreements. With two sampled hands, the model preferred native on 121 of 140 strict menus and V11 on 19. The prepared scorer took 10.01 ms at p95 with a warm worker. These measurements describe the model’s rankings and the cost of scoring a menu. A buyer using those rankings needs a full-game comparison. [Numerical results, timing and grader](../v13-pricing/native-value-menu-singleton-result.zip)

## Which native sales should V11 review?

This seller reviews an original offer when Compact256 would accept and V11 would decline. The earlier seller already declined a sale when every buyer hand consistent with public information would gain more immediate scoring potential than the seller. The new version also declines when the seller would give more cards than it receives and the trade does not improve funding for any road, settlement, city or development card, including through a bank or port exchange. Compact256 still proposes prices, handles counteroffers and deal selection, and plans physical moves.

Each focal player took all four seats on the same twelve boards against one native V12 and two V11s. All 192 games finished. The new seller won 18/48, compared with 14/48 for native V12, 15/48 for V11, and 17/48 for the earlier seller. It gained five wins and gave up one against native, with a net gain on four boards and ties on the other eight. Its paired difference was +8.33 percentage points (95% whole-board interval +2.08 to +14.58, exact two-sided sign-flip p = 0.125). Against V11 it gained +6.25 points (−14.58 to +25.00), and against the earlier seller it gained +2.08 points (0.00 to +6.25). The first screen met the registered criteria for a fresh repeat. [First-screen games and grader](../v13-pricing/w8-screen-one.zip)

The new seller declined seven additional offers across five boards. Each matching offer paid the earlier seller at the original two-for-one price. With the new seller, five offers closed without a partner, one buyer cancelled, and one buyer paid another seller at the original price. In that last trade, the other seller gave wool and grain for a brick. The 41 assignments without a new refusal matched the earlier seller on recorded gameplay and worker counts. Seller-reply p95 was 82.41 ms versus 85.03 ms for native. Bid-through-next-move p95 was 117.75 ms versus 119.93 ms. [Matched refusals and payments](../v13-pricing/w8-first-card-loss-screen-one.json) · [Goods exchanged](../v13-pricing/w8-first-refused-prices.json)

### Fresh 16-board repeat

The repeat resolved 256/256 games on fresh boards in the same mixed field. Its gate required two net wins against each release, one against the earlier seller, at least six strict refusal turns across four boards, and four matched assignments that the earlier seller lost. The gate also required 59 strict pairs per comparison, a mean-place increase of at most 0.125 and bid-through-next-move p95 within 20% of native.

| Control | Latest seller | Control wins | Gains / reversals | Paired difference (95% whole-board interval) |
| --- | ---: | ---: | ---: | --- |
| Earlier seller | 27/64 | 26/64 | 3 / 2 | +1.56 pp [−3.12 to +6.25] |
| V11 posterior | 27/64 | 12/64 | 20 / 5 | +23.44 pp [+6.25 to +40.62] |
| Native V12 | 27/64 | 27/64 | 3 / 3 | 0.00 pp [−6.25 to +6.25] |

Against V12, the gain was 0.00 points on 63 strict pairs (−6.35 to +6.35) and +1.64 points on 61 strict pairs without a patch (−3.33 to +6.90). Across all four arms, 5 games had a fallback and 4 games had a replica patch.

The new rule declined 15 sales on nine boards. Fourteen offers closed without a partner and one settled on revised terms with another seller. On the first new refusal in each of the 11 affected assignments, ten offers had paid the earlier seller in the matched game. All ten now closed without payment. The eleventh offer paid another seller under both policies. The two sellers won five and four of the 11 affected assignments. In the other 53, their gameplay and native search counts matched, and both won 22. The strict comparison recorded 14 changed turns across nine boards and seven assignments that the earlier seller lost. [Matched refusals and payments](../v13-pricing/w8-first-card-loss-screen-two.json)

Seller-reply p95 was 94.04 ms for the new seller and 94.61 ms for native V12. Bidding through the following move took 125.79 ms and 127.22 ms respectively at p95. The tie with V12 missed the required two-win lead, so the seller stopped before the 160-board confirmation. [Repeat games and grader](../v13-pricing/w8-screen-two.zip)

Across both development screens, the new seller won 45/112, native V12 won 41/112, the earlier seller won 43/112 and V11 won 27/112. The new seller gained eight wins and gave up four against native, a difference of +3.57 points (95% interval −0.89 to +8.04, resampling boards within each stage). This estimate includes the first screen that qualified the seller for the repeat. [Combined seller results and grader](../v13-pricing/w8-seller-pooled.zip)

Across 152 boards in twelve mixed-table development stages, native V12 won 215/608 and V11 won 152/608. The paired difference was +10.36 points (+5.59 to +15.13) when resampling whole boards within each stage. The difference was +9.25 points (+4.46 to +14.04) on 584 strict pairs without replica patches. [152-board comparison and grader](../v13-pricing/pooled-release-through-w8-repeat.zip) · [136-board input used by the grader](../v13-pricing/pooled-release-through-w8.zip)

## Should the seller fund a rival’s development card?

This seller starts from the player that already reviews native sales and counteroffer purchases. Suppose native would accept an original offer, V11 would decline, and the earlier seller would let the trade go through. With cards still in the deck, the rule asks whether every buyer hand that could pay was unable to afford a development card even through a bank or port, but could buy one directly after the trade. The seller declines only if the same sale neither makes a development card affordable for itself nor increases the scoring value of a build it can fund.

All 192 games finished on 12 fresh boards against one native V12 and two V11 opponents. Each focal player took all four seats. The new seller won 18/48 and finished in place 2.06 on average. It needed to at least tie all three controls to advance.

| Control | Control wins | Seller gains / reversals | Seller minus control (95% whole-board interval) |
| --- | ---: | ---: | --- |
| Native V12 | 19/48 | 2 / 3 | −2.08 pp [−10.42 to +6.25] |
| Released V11 | 11/48 | 14 / 7 | +14.58 pp [−6.25 to +37.50] |
| Earlier combined buyer and seller | 18/48 | 1 / 1 | 0.00 pp [−6.25 to +6.25] |

The new seller declined five trades that paid the earlier seller on the same original terms. All five now closed without a partner. In those five assignments, each seller won two games, with one win gained and one lost. On those same five assignments, the new seller also gained one win and gave up one against native V12. Its one-win deficit against native came from the other 43 assignments, where the new seller and its parent matched on recorded gameplay and native search counts. The referee verified the payments and closures. The records establish the rival’s ability to buy a card at that moment. They do not establish whether the rival bought one later. [Matched invitations, goods and payments](../v13-pricing/w9-first-funding-refusals.json)

The rule acted on five strict turns across four boards, including three assignments the earlier seller lost. The minimum was six turns on four boards and four such losses. Warm bidding through the next move took 125.12 ms at p95, versus 124.51 ms for native. With 47 strict, patch-free pairs, the difference against native was −2.13 points (−10.87 to +6.52). The seller stopped at the first screen. [Games, timing and numerical verifier](../v13-pricing/w9-screen-one.zip)

Across 164 mixed-table development boards, native V12 won 234/656 and V11 won 163/656. Native gained 150 wins and gave up 79 on matched seats. The difference was +10.82 points (95% interval +6.25 to +15.55, resampling whole boards within each of 13 stages). On 631 strict pairs without replica patches, native led by +9.98 points (+5.37 to +14.67). All 656 release-control pairs resolved. [164-board results and reproducible calculation](../v13-pricing/pooled-release-through-w9.zip)

## When native and V11 choose different deals

A buyer can agree to the original price, pay a counteroffer, or withdraw. On a menu with a payable counteroffer, this experimental buyer first asks native V12 and V11 what they would choose. If their choices differ, it evaluates both choices and a withdrawal on the same two sampled sets of hands. It switches to V11 only when V11’s choice gives the buyer a higher average estimated chance of winning than every other distinct choice, by more than one part in a million. If V11 would withdraw, the comparison is between the native deal and withdrawal.

On 154 recorded disagreements, two fresh CPU sessions each scored 682 positions and reproduced every choice. Of 140 menus that passed the strict game checks, the rule selected V11 on 18, across 17 turns and 11 boards. Eleven switches replaced a native withdrawal with a payment, including nine counteroffers. Six selected a different payment and one withdrew from a counteroffer that native would have paid. These changes touched 13 board-and-seat assignments, of which native had lost 12. A replay identifies where another choice was available. Its effect on wins requires playing the remaining turns with that choice. [Replay, criteria and numerical verifier](../v13-pricing/w10-cpu-result.zip)

The buyer then completed 48 games on four fresh technical boards. Across its 16 assignments it scored 44 menus where the policies disagreed. It kept native on 36 and changed eight decisions over five assignments. The referee confirmed four original payments, three counteroffer payments and one withdrawal. Those seven payments exchanged 11 cards for 10. Scoring worked on all four boards, with zero service errors, fallbacks or repairs. Bidding through the following move took 129.16 ms at p95 for the buyer and 121.47 ms for native, within the 20% limit. This measurement includes time spent acquiring the scoring service during bidding. The first acquisition took 85.52 ms. Once the service was warm, the additional review after native returned its choice took 8.52 ms at p95 across 43 menus. The buyer passed the timing and market checks and advanced to the fresh 12-board strength screen. [Technical games, actual payments and grader](../v13-pricing/w10-referee-technical.zip)

### First strength screen

All 144 games finished on twelve new boards against one native V12 and two V11s. The scored buyer won 13/48, native V12 won 12/48 and V11 won 10/48. Against native, the buyer gained two wins and gave up one, for +2.08 percentage points (95% whole-board interval −4.17 to +8.33). Against V11 it gained ten and gave up seven, for +6.25 points (−6.25 to +18.75). All 48 pairs against native passed the strict checks without patches.

The buyer used a V11 choice on 13 of 122 disputed menus. Seven times it paid a counteroffer that native would have declined. Three times it withdrew from a counteroffer native would have paid. The remaining three changes selected another deal, twice a different counteroffer and once an original offer. In total the referee settled ten changed purchases and three withdrawals. The buyer paid 12 cards and received 13 on those purchases. The 13 changes occurred on twelve turns across seven boards. On the 12 affected assignments, the buyer won three games and native won two. On the other 36, both players finished in the same place each time and won ten games each.

Bidding through the next move took 128.77 ms at p95, versus 124.31 ms for native. The warm price review after receiving native's choice took 9.19 ms at p95. The buyer passed all first-screen criteria and advanced to an independent 16-board repeat, which requires at least two more wins than each release. [Games, verified choices, uncertainty and timings](../v13-pricing/w10-referee-screen-one.zip)

Across 176 development boards in the same mixed field, native V12 won 246/704 to V11’s 173/704. The paired gain was +10.37 points (95% interval +6.11 to +14.77, resampling boards within each of the 14 stages). The 678 strict pairs without replica patches gave a gain of +9.73 points (+5.40 to +14.16). These totals compare the two releases across studies. The scored buyer played only the boards assigned to its own study. [176-board release comparison and grader](../v13-pricing/pooled-release-through-w10.zip)

### Independent repeat for the scored buyer

The same buyer played all four seats on 16 fresh boards. All 192 games finished. It met the repeat requirement of two more wins than each released player. The following comparisons pair the same physical board and seat and resample whole boards for each 95% interval.

| Control | Buyer wins | Control wins | Buyer gains / reversals | Paired win-rate difference |
| --- | ---: | ---: | ---: | ---: |
| Native V12 | 21/64 | 18/64 | 4 / 1 | +4.69 pp [−3.13, +12.50] |
| Released V11 | 21/64 | 13/64 | 16 / 8 | +12.50 pp [+1.56, +23.44] |

The model reviewed 176 disagreements and changed 26 choices. The referee recorded seven payments at the original price, 13 payments at a revised price and six withdrawals. The 20 purchases exchanged 35 cards for 35. Those changes occurred on 25 buyer turns in 19 assignments. All four gains and the one reversal against native occurred in those 19 assignments. On the other 45, the buyer and native had the same win outcome each time.

The scorer worked on all 16 boards with zero service errors or replica repairs. Two buyer games, three native games and two V11 games recorded a worker fallback. The strict comparison retained 61 pairs against native (20 wins to 17) and 60 against V11 (20 to 11). Bidding through the next move took 127.16 ms at p95 for the buyer and 125.56 ms for native. The additional warm review took 8.06 ms at p95. [Repeat games, payments and independent grader](../v13-pricing/w10-referee-screen-two.zip)

Both sampled hands favored V11 on 18 of the repeat’s 26 changed choices. On the other eight, one hand favored V11 and its average advantage cleared the score margin. Across the two screens, native and V11 chose two different payable deals on 61 decisions. Walking away ranked above both deals twice. The scored buyer paid the native price on those two decisions. [Sampled-hand rankings and reproduction](../v13-pricing/scored-buyer-world-ranks.zip)

Across the two development screens, the buyer won 34/112, native V12 won 30/112 and V11 won 23/112. The paired gain was +3.57 points against native (95% interval −1.79 to +8.93) and +9.82 against V11 (+1.79 to +17.86). These intervals resample whole boards separately within the 12-board and 16-board screens. [Two-screen comparison and reproducible calculation](../v13-pricing/w10-referee-cross-stage.zip)

Both screens qualified the buyer for the 160-board confirmation. Each player gets 640 assignments on fresh boards. Against each release the registered criteria require at least an eight-point gain overall and a four-point gain on at least 608 strict pairs, with positive lower 95% bounds for both gains. Mean finishing place must also be at least as good as each release.

The published actor and receipt replay reproduce all 385 reviewed menus on the independent repeat. The replay verifies the predictions, the recorded final choice and the separate referee cash totals. An authorized installation can restore the 256-file evaluator and run the original manifest through the shared runner. [Reproduce the scored buyer and inspect one actual trade](../../../research/scored-buyer/README.md)

### Which games did V11 win that both Compact256 players lost?

V11 won 14 of the 112 matched board seats that both native V12 and the scored V13 buyer lost, seven on each development panel. That was 12.50% of all assignments (95% whole-board interval 7.14% to 17.86%). The two Compact256 players won 36 distinct assignments between them. Choosing the better of those two completed games for each seat in hindsight would have gained six wins over native. An eight-point gain on these boards would require nine.

| Player on the 14 seats only V11 won | Offers sent | Purchases at original / revised prices | Sales at original / revised prices | Cities built | Development cards bought |
| --- | ---: | ---: | ---: | ---: | ---: |
| V11 | 424 | 75 / 49 | 111 / 91 | 32 | 76 |
| Native V12 | 204 | 52 / 55 | 67 / 49 | 20 | 55 |
| Scored V13 buyer | 213 | 57 / 55 | 74 / 49 | 20 | 59 |

A sale is a settled trade on another player’s invitation. V11 completed 202 sales on these 14 seats, compared with 116 for native V12 and 123 for V13. V11 also sold more often in the 89 games it lost. The three players made different placements and purchases as well as different pricing decisions. Measuring the contribution from seller pricing requires keeping the physical planner fixed. [Complete matched outcomes, signed trade totals and reproduction](../v13-pricing/three-player-win-overlap.zip)

### Desktop counteroffer replay

Across three completed JSettlers Practice tables, 51 original offers settled immediately, 46 revised offers were paid and 31 buyer cancellations closed unpaid. Wallet changes reconciled for all 128 closures. Of 77 recorded buyer-choice frames, 75 had a live counteroffer. None still had a pending original acceptance.

Replaying the scored buyer at 17 archived native requests retained the native action on every menu. Seven were agreements with V11. On the ten disagreements the scorer could access the buyer's public hand posterior, but the unlimited Practice bank supplies no finite stock vector. All ten reached the public-world check and kept native before making a value request. The replay supplied zero predictions and measures no change in desktop win rate.

An event-derived ledger reconciled public resource circulation on all 1,269 frames. It recovered at least one posterior hand assignment consistent with both the recorded circulation and sellers' funding on 15 of the 17 menus, including nine disagreements. Circulation exceeded 19 for one resource on five frames. The finite-bank scorer takes five numeric stock inputs, so reproducing circulation addresses only part of a desktop port. [Practice replay totals, source and portable verifier](../v13-pricing/w10-practice-fit.zip)

### Released players across the mixed studies

Across 192 development boards in 15 stages, released native V12 won 264/768 and released V11 won 186/768. Native gained 171 wins and gave up 93 on matched seats. Its paired lead was +10.16 percentage points (95% interval +6.12 to +14.32, resampling boards within each stage). On 734 strict pairs without replica patches, native won 245 to 174 for a gain of +9.67 points (+5.58 to +13.90). The scored buyer’s own strength screens cover 28 of these boards. [192-board release comparison and grader](../v13-pricing/pooled-release-through-w10-repeat.zip)

## Verify the results

The [supplier-routing data](pricing-supplier-results.json.gz) contains the original checksummed registrations and result indexes, plus projected per-seat endpoints, worker health, trade counts, and timing samples. Each projected block records the original block checksum. The projection covers all 352 games. You can recalculate the board bootstrap, exact sign-flip test, healthy subsets, and timing percentiles using NumPy. The data file’s SHA-256 is `5c4e7ca5f8ea90212d5612bc9631ec340ea3102c3b13859658412ebbe18320ce`.

```sh
python docs/experiments/v12-release/verify_pricing.py
```

The [supplier-routing patch](supplier-routing.patch) shows the exact first-party changes from the preceding frozen evaluator `d90ddae0047a7954533a7e6174e30d27d64c4f910b92577d6f2a8d95697e6be4` to `ce70129c11cd6b8677eae345703c04d62aa5e8aadb692e170285c02f239e65af`. It covers the policy, evaluator routing, and runtime binding. The portable data contain game measurements and fingerprints. The evaluated worker and models use separate authorized installations.

The [rescue source patch](scoring-rescue.patch) shows the two first-party source changes from the supplier experiment's evaluator to `cf32e6ef75f21c219ffe178684d884b7324460fc899b88e6d675b35cc0dba5be`. The [rescue data](pricing-rescue-results.json.gz) contain the separate enrollment, projected receipts for 32 games, promotion gate, and original checksums. The data file’s SHA-256 is `2a0331828017631efa037feef74a4d68ae208015abc0e0fe9dc98581f4fb821c`.
