# Planning for the rival’s next purchase

**The feature is available as an opt-in.** Stock and the new planner won the same 26 of 96 independently assigned games. The new planner delayed two actual rival claims and secured one different settlement. None of the changes added a focal win. [Matched outcomes and full traces](arena/README.md)

The four-player planner forecasts which settlement, city, road or development card each rival can buy, including the option to pass. It uses the focal player’s public observation, plausible rival hands, piece and bank availability, port exchanges and turn-ordered production. Paying for a road can change a rival’s preferred purchase even when the site remains connected. Passing a resource in a domestic deal can let a rival settle during the current turn. [Purchase forecast](../../../src/colonist_rl/planner/rival_purchase.py)

```sh
uv run colonist-rl simulate --candidate planner --rival-purchases --games 4
```

Python callers can use `from colonist_rl.planner import RivalResponsePlanner` and use one instance per player per game. Both `act` and `propose` use the native legal menu and ordinary v8 planning state. Evaluation outputs include `rival_purchase_changes` by action type. [Policy entry points](../../../src/colonist_rl/planner/rival_response.py)

## The decisions it changes

- Before accepting or proposing an exchange, the planner compares the rival’s chance of buying an exact site or blocking it from next door with and without the transferred cards. Both estimates condition on the rival being able to provide its part of the deal. A veto requires at least 50% resulting exposure and an increase of at least 30 percentage points. A newly affordable scoring purchase for the focal seat raises that threshold. The focal proposer can buy first, so the rule protects affordable same-turn settlement routes and immediate point finishes. The policy compares legal proposals or responses stock v8 would have made. [Trade decision code](../../../src/colonist_rl/planner/rival_response.py)
- Before an ordinary paid road or settlement, it compares up to three alternatives with named destinations using each branch’s post-purchase hand and public road network. It prices what happens to the original site as well as the alternative. If the selected road can be followed immediately by a settlement, it verifies the remaining resources and vertex against the next real menu. It retains certified wins, protected awards, funded stock scoring sequences, and stock purchase orders that can already secure both sites. Public changes to roads, buildings and hands trigger a new comparison at the next eligible decision. [Road and spending controller](../../../src/colonist_rl/planner/rival_destination.py)
- The two parts can be isolated with `RivalResponsePlanner(trade_responses=False)` or `RivalResponsePlanner(road_decisions=False)`. The model prices offers that are actually available. Future domestic proposals, hidden development-card plays and player negotiations are outside the immediate purchase forecast. A revealed trade or card play supplies a fresh observation. [Focused regressions](../../../tests/test_rival_response.py) · [Road planning tests](../../../tests/test_rival_destination.py)

## What the forecasts get right

On **249 public decisions from 32 held-out simulator boards**, the model predicted the next purchase type or pass correctly 173 times. A frequency model trained on 16 other boards got 144 right. Five-class Brier was 0.397 after updating for the observed road or deal, against 0.420 before the update and 0.602 for purchase frequencies. The improvement over the pre-action estimate was concentrated in the six accepted deals. On 130 roads alone the scores were 0.497 after and 0.499 before. When the rival actually settled, the forecast ranked the correct vertex first among settlement sites 24 of 26 times. It predicted settlement as the top purchase on only 11 of those 26. [Held-out breakdown](checks/README.md)

In **seven held-out human league games**, the forecaster called the next purchase type or pass correctly on **57 of 96** scorable roads, against 40 for the purchase-frequency benchmark from five other games. Its Brier score was 0.582 against 0.739. Seven predictions shared a subsequent human decision. Keeping only one per decision gave 53/89 versus 36/89. The six actual settlements each had just one directly connected open site, and the model jointly predicted the purchase and vertex three times. Only four of the 96 observations preceded the first ambiguous private event in their reconstructed game. These replays measure prediction of human choices. The competitive games below measure wins against simulated opponents. [Human decisions, uncertainty and coverage](humans/README.md)

Three selected replays show what a fresh observation contributes.

| Position | Forecast and action | Observed consequence |
| --- | --- | --- |
| Rival trades for its last wood at port 47 | Giving the wood raised estimated closure from 0% to 91%. The general rule declined in all four archived continuations. | Under historical v8 this delayed the rival 4–12 table turns and won three of four versus two. The current v8 already rejects that same offer. |
| Rival already has a road to 20 | A new focal road made the rival more likely to buy a development card. After its public roll, the modal prediction was pass after the stock edge and buy a card after the new edge. | The rival saved for and settled 20 against the first road. It bought a card against the second and left 20 to the focal player. |
| Rival can build next door at 32 | Immediately after the focal road, estimated closure of 31 was about 9% on both branches. After the rival’s Year of Plenty choices were public it was 88% on one branch and zero on the other. | The rival built its road and settlement on the high-exposure branch. The model recognized the block once the card was revealed. |

The stock position and complete native action history reproduced on each original replay. The new road controller retained the stock road at both historical road roots. [Port-47 counterfactuals](checks/site47.json) · [Branches for sites 20 and 31](road-replays/README.md)

## Fresh four-player games

The screen uses 96 independent, seat-balanced boards against three v8 opponents or a mixed field of v8, ore–wheat–sheep and port specialists. Each board has a stock, trade-only, road/spending-only and combined game with identical initial layout and deck and matched random rolls and steals. The native baseline is commit `89209e3d`. A payable-second-site safeguard was corrected before any new candidate outcomes were examined, and all 288 candidate games were restarted under the final source hashes. [Registered thresholds](arena/PROTOCOL.md) · [Correction and source provenance](arena/correction.json)

| Candidate | Focal wins | Wins against three v8 players | Wins against the mixed field | Histories different from stock |
| --- | ---: | ---: | ---: | ---: |
| Stock v8 | 26/96 | 16/48 | 10/48 | — |
| Trade checks only | 26/96 | 16/48 | 10/48 | 2 |
| Road and spending choices only | 26/96 | 16/48 | 10/48 | 1 |
| Combined | 26/96 | 16/48 | 10/48 | 3 |

On peer board 811410070, the focal seat bought road 3 and immediately settled vertex 3 on turn 17. Stock settled vertex 5, leaving 3 open until a rival blocked it from 2 on turn 47. Stock won on turn 69 and the new planner won on 81. The new planner recovered stock’s site 5 on turn 29. The combined player also declined two incoming trades. No road-versus-road redirection or outgoing trade suppression occurred on the panel. The independent confirmation stayed unopened under the registered criteria. An audit of 16 balanced boards found that the rival forecast ran 187 times across 33 road or spending decisions and 38 times across 19 trade decisions. The comparisons frequently supported stock’s choice. [Paired results and decision timelines](arena/README.md) · [Decision coverage](arena/coverage-summary.json)

Two accepted stock offers on these boards let the proposer immediately occupy or block a site within one road of the focal player. The general trade rule detected both. The paired diagnostic changed only that one acceptance. On board 811410023 supplying sheep took the estimated risk at 7 from zero to 52%. Declining delayed the rival’s neighboring settlement at 6 from turn 31 to 35 and changed which opponent won. On 811410033, supplying brick took estimated risk at 0 from zero to 79%. Declining delayed the rival’s exact purchase from turn 17 to 21. The focal seat lost both games under either one-off decision. The positions were selected by their observed stock outcome. [Two verified trade branches](arena/exposed-offers.json) · [Frequency among all stock offers](arena/stock-offers-summary.json)

## Verification

The 96-board decision screen contains 384 complete native games. The purchase prediction study uses 48 other boards. The historical continuations reuse their original positions and matched chance sequences. These scopes are reported separately. The commands below verify the native results against pinned gameplay and recompute the public forecasts. [Competitive runner](arena/reproduce.py) · [Prediction and historical trade runner](checks/reproduce.py)

```sh
.venv/bin/python docs/experiments/v8-rival-purchase/arena/reproduce.py check
.venv/bin/python docs/experiments/v8-rival-purchase/checks/reproduce.py check
.venv/bin/python docs/experiments/v8-rival-purchase/road-replays/study.py check
PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-rival-purchase/humans/study.py check
```
