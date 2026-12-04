# When should the agent buy the threatened settlement first?

The challenger can spend one hand differently when it can pay for an exact settlement on its current turn. It compares what happens if it buys the site immediately with what happens if it completes v8's other purchase. It uses the real public hand, legal exchanges, ports, existing planning memory and publicly guaranteed bank stock. Connected sites and sites one paid road away qualify. The release planner continues to handle domestic offers and every later turn. [Spending policy](player.py) · [Registered thresholds](PROTOCOL.md)

## Fresh results

**Keep the spending rule experimental.** On the independent 64-board screen the repaired chooser won 16 games against 15 for v8. Exactly one complete game changed, giving a paired difference of +1.56 percentage points (95% interval 0.00 to +4.69; one-sided paired sign test 0.50). The challenger completed its only changed route. Four boards supplied five priced choices among 859 spending menus. Stock settled on three of those choices and built a city on two. Of the five quoted target sites, four stayed open for the eight-turn window under natural stock play and a rival took the fifth. The 64-board reserve remained closed. [Independent wins and coverage](repair-screen-summary.json) · [All fresh decisions and outcomes](repair-screen-games.jsonl.gz)

On mixed board 811385051, seat 1 had five points and three wood, two brick, one sheep, one wheat and one ore on turn 47. Stock wanted to settle its remembered 12. Deferring alternative 47 produced a 30.4% rival-first forecast, almost entirely an exact settlement by seat 2. Deferring 12 produced a 0.58% rival-first forecast. Stock settled 12 and bought road 41. Seat 2 took 47 on the next table turn; stock eventually lost with seven. The challenger bought road 61 and settled at 47 immediately, recovered 12 on turn 55, and won with a city on 12 on turn 63. [Native purchases, predicted seat and endpoints](observations.json)

From the original public position, the rival's road already touched 47, while the focal player needed one road. Seat 2 played immediately next. The public ledger placed its five cards exactly at two brick, one sheep and two wheat. It needed wood. The site offered five ore pips and a 3:1 port. Stock's site 12 offered seven pips split across wood and sheep and had no rival within one road. On turn 48, seat 2 offered the focal player a wheat for a wood. Stock v8 accepted, and seat 2 immediately spent the wood on 47. In the secured-site branch seat 2 offered a brick for an ore to seat 3, was refused and passed. The postgame action histories expose the specific trade mechanism; the rival's predecision hand bounds and road access were already visible to the focal agent. [Public hand bounds, road distances and actual offers](winning-case.json)

On all three additional roll-and-steal sequences at that same decision, seat 2 again took 47 on the very next turn whenever stock settled 12. The challenger purchased 47 on turn 47 and eventually recovered 12 on all three tapes, on turns 67, 63 and 63. Stock won twice across those three additional games and the challenger once. Including the original makes **two wins in four futures for each alternative**, despite complete separation in who got settlement 47. These four futures share one board, seat and starting hands. [Registered continuation winners](repair-futures-summary.json) · [Full outcome timelines](repair-futures-games.jsonl.gz)

A third branch kept stock's settlement 12 and declined only seat 2's wheat-for-wood offer on turn 48. The rival eventually took 47 on all four tapes, on turns 52, 56, 52 and 60. The delay gave the focal player three wins in four, versus two for stock and two for immediately securing 47. In the original game, refusing the trade turned the stock loss into a win even though the rival occupied the port four turns later. This trade was selected after examining the observed reversal; it offers a concrete test case for pricing a sale that completes a rival's purchase. [Matched accept, decline and buy-first branches](veto.json)

## Which of two payable settlements should v8 choose?

A separate 48-board native survey found five positions in which v8 was buying a settlement and an economically comparable alternative was immediately legal. Four alternatives were adjacent to stock's intersection. In those positions spending on either intersection permanently closed both, so the comparison counted only additional rival building sites protected exclusively by one move. This removed the double counting that would reward both branches for preventing the same future opponent settlement. [Registered choices](direct/PROTOCOL.md) · [Collected public roots](direct/collect.jsonl.gz)

We forced both purchases on the original rolls and three alternate futures per root. Stock won **2/20** and the alternate sites won **6/20**, with four gains on three physical boards. The decision rule recommended a different purchase on only one of those five boards, where six additional effective production pips favored vertex 53 over adjacent 24. Both branches lost all four there. Across all twenty pairs, zero rival settlements occurred at an intersection uniquely protected by one of the two actions in the eight-turn window. The rule missed all four gained wins. The alternative-site result motivates better economic ranking of the viable locations and cannot identify a tournament win-rate improvement. [Per-board outcomes](direct/forks.jsonl.gz) · [Conditional counts](direct/forks-summary.json)

| Board | On-turn stock → alternative settlement | Adjacent | Stock / alternative wins in four futures |
| --- | --- | --- | ---: |
| 811382006 | 48 → 46 | Yes | 0 / 1 |
| 811382011 | 48 → 46 | Yes | 0 / 0 |
| 811382015 | 39 → 38 | Yes | 2 / 3 |
| 811382040 | 26 → 28 | No | 0 / 2 |
| 811382046 | 24 → 53 | Yes | 0 / 0 |

## Why the first screen saw no forecast

The initial 64-board panel tied stock at 12/64, with zero quotes over 870 spending menus. Stock's action projector checks that the submitted initial position equals its original public position. The spending player had first tightened the bank bounds for its funding proof. Those two positions can differ even when the selected purchase is in the actual legal menu. The repaired actor applies a strict public step to each actual legal root purchase with its tightened bank. [Original screen](screen-summary.json) · [Repair and its independent registration](REPAIR.md)

On the first 16 original boards, 190 decisions reached the comparison. The original rejected 39 qualifying build or exchange roots, and the repair projected all 39 correctly against the native hand, buildings, roads, remaining pieces, public score and award holder. Of 190 decisions in the repaired trace, 84 had no intersecting rival reach, 35 had no reachable own site, nine concerned sites already closed or still payable after stock spent, and 61 lacked a competing funded route that passed the other tests. One choice remained. The repaired policy priced four menus on four boards across the entire original 64 and won 13/64 versus 12/64. Those are reused diagnostic boards. [Matched native projections and exclusion counts](root-audit.json) · [Reused-board results](repair-reused-summary.json)

## What the forecast means at a spending decision

A hand that can already buy the site can make its own arrival probability look high. The forecast used for spending instead projects the competing action, its funded follow-through and the remaining scoring purchases, then ends that turn. From this public position, the forecaster quotes who will claim the exact site, who will close it from a neighboring intersection, and whether it will remain open through the next seven table turns. The focal player has already spent and passed in this counterfactual. The rival must still choose to build there. The hidden face of a purchased development card is unavailable to this projection. Estimates of the post-spend hand and subsequent moves can be wrong.

The rival-first estimate must reach 15%. If the incumbent would have built a different settlement, the intervention also prices that destination after taking the alternative. At equal cost the second site must be at least ten percentage points more exposed. Extra exchanges, extra roads and foregone production raise that threshold. The alternative must preserve current-turn projected scoring. When v8 can complete both purchase plans that turn, the order normally remains its own. [Decision and continuation checks](player.py)

## Could the earlier search player actually secure settlement 31?

On board 811361011, the focal player had three own turns before seat 3 settled at 32 and closed the target in the alternative road branch. We reconstructed all eight ordinary decision menus on turns 35, 39 and 43, including the exchanges before the road purchases. None had a provably funded route to settlement 31 through the current hand, ports and up to three remaining roads. At the start of the last spending sequence the focal hand held four brick and one sheep. A three-brick trade bought one wood. Buying either award road then left a single sheep. Edge 39 connected the site immediately, but the focal player still needed wood, brick and wheat.

At the resulting post-road decision the forecast put 3.7% on focal acquisition of 31 and 10.0% on an opposing adjacent settlement within eight turns. Seat 3 built adjacent 32 two turns later. Stock bought road 7. In that branch the site stayed open through the eight-turn horizon and the focal player built adjacent 30 on turn 51, just beyond it. The archived native actions, endings and winner hashes matched both originals. [Hands, legal payment proofs and exact chronology](edge39.json) · [Original road intervention](../../v8-road-continuations/search/README.md)

## What happened to the three previously displaced settlements?

The previous purchase chooser had given up a stock win in each of three games after replacing a connected settlement. We reconstructed both original full histories and inspected each declined site at the actual end of that spending turn. On 811352001 the focal player immediately closed stock's vertex 47 by settling neighboring 45. On 811352004 it postponed 30 to buy a city, faced zero forecast rival-first risk from the actual pass, and acquired 30 four turns later. On 811352005 it took the road award before building 23. The actual pass forecast a 0.56% chance of a rival closing 23; the focal player built it eight turns later. No rival deprived the focal player of any of these three destinations. The original losses also involved resource spending and rival timing elsewhere. These known cases test the proposed mechanism separately from the fresh comparisons. [Matched original branches and forecasts](prior-positions.json)

## Reproduction

Run these commands from a clean checkout of the registered v8 revision `63b5c19e` with the study files in place and project dependencies installed. The study expects these pinned sources. The two initial registrations differ in four arena reporting lines added before any fresh game started. Both use identical schedules and decision rules. [Release identity and fixed assignments](freeze.json) · [Initial registration](freeze-initial.json) · [Exact accounting change](registration.json)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-destination-race/spending
.venv/bin/python "$lane/study.py" run --stage screen --workers 3
.venv/bin/python "$lane/study.py" run --stage futures --workers 2
.venv/bin/python "$lane/study.py" check --stage screen
.venv/bin/python "$lane/study.py" replay --stage screen
.venv/bin/python "$lane/repair.py" run --stage reused --workers 2
.venv/bin/python "$lane/repair.py" run --stage screen --workers 3
.venv/bin/python "$lane/repair.py" run --stage futures --workers 2
.venv/bin/python "$lane/repair.py" replay --stage screen
.venv/bin/python "$lane/root_audit.py" check --workers 2
.venv/bin/python "$lane/observations.py" check
.venv/bin/python "$lane/edge39.py" check
.venv/bin/python "$lane/prior_positions.py" check
.venv/bin/python "$lane/winning_case.py" check
.venv/bin/python "$lane/veto.py" check --workers 2
.venv/bin/python "$lane/direct/forks.py" run --stage collect --workers 3
.venv/bin/python "$lane/direct/forks.py" run --stage forks --workers 3
.venv/bin/python "$lane/direct/forks.py" replay --stage forks
```
