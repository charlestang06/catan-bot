# What changed in the Catan planner

The default four-player policy is now `public-planner-v8`. At seven to nine known points it can play Road Building before rolling when the free roads will claim Longest Road and win immediately. On a rolled turn it can also prove a finish that uses an affordable purchase after the free roads. It checks the available pieces, blocking settlements and legal edges on the current board. The same proof can protect the winning hand from an outgoing trade. [Production policy](../../../src/colonist_rl/planner/policy.py) · [Finisher and exact replays](finish/README.md)

## Winning with the card

Under the protected prices used in the original comparison, v8 won one and two of its own turns earlier than v7. On 96 fresh boards the two policies took identical actions and each won 38 games. The focal player never held a playable Road Building card at seven to nine points in that panel. A separate check cloned fresh positions and gave the player an old card from supply. Across 165 eligible menus on 24 boards, the solver found 13 winning lines on seven boards. All 13 won under native game scoring, both when executing the certificate and when letting v8 play. One player with seven points built free edges 7 and 34, then settled vertex 24 to win. This validates a new capability and leaves its effect on ordinary win rate unresolved. [Full games and card-exposure test](finish/README.md)

A further matched comparison with protected pricing found 82 wins for each version on 256 boards. V8 changed the moves in one game. It took two free roads to settle site 50 on turn 71, eight table turns before v7 won the same game. [Full games and verified route](../v8-pricing-at-scale/version-comparison/README.md)

## Getting from a road to its settlement

V7 reached 19 of 23 named destinations from the earlier study. Three of the four missed sites stayed open and connected for the rest of the game. The player never held or could bank-trade for the settlement recipe at those sites. At site 53 it twice lacked only wheat and spent wood and brick on another road. The first of those roads claimed Longest Road, and the second extended it after a rival tied its length. In a different game, site 46 **was** a legal purchase twice. The player chose site 35, then settled adjacent site 45 and closed 46. Switching can also pay off. On another board v7 kept site 14 through a city purchase, finished its second connector, and settled for seven ore pips and a sheep pip in a 10–9 win. [Road-by-road reconstructions and award checks](roads/RESULT.md)

The project now estimates arrival within two and eleven own turns using the remaining route, cards, production, alternative sites and public rival pressure. The training panel contained 237 distinct sites from 96 games. On 238 sites from 96 other boards, v7 acquired 192 by its eleventh following turn (80.7%). The original economic calculation averaged 92.3%, and the new estimate averaged 83.7%. The packaged model reduced eleven-turn Brier error from 0.1608 to 0.1309. All 238 public positions reproduced the original fitted probabilities. In three cases the implementation brought the two estimates together so a shorter deadline could never be more likely than a longer one. A rule that would switch a low-probability road to an available competing purchase changed zero decisions across the 96 held-out games. Both policies won 35. [Forecast scores and intervention](roads/RESULT.md) · [Packaged model verification](roads/package-parity.json)

After the planner chooses a paid road, its current destination records the exact site and remaining edges. The following call estimates arrival under v7's observed continuation policy. It applies to first nominations on supported one- and two-road routes, with the acting player at two to six points. Keep one set of previously scored sites per seat and game. The lookup uses the current public observation and leaves move selection under the planner's control. [Forecast API](../../../src/colonist_rl/planner/settlement_arrival.py)

```python
from colonist_rl.planner.settlement_arrival import forecast_settlement_arrival

action = planner.act(view)
plan = planner.destination_plan
if action.kind == "BUILD_ROAD" and plan is not None and plan.target is not None:
    forecast = forecast_settlement_arrival(
        view, action, site=plan.target, route=plan.route, previous_sites=previous_sites
    )
    if forecast is not None:
        previous_sites.add(forecast.site)
        print(forecast.site, forecast.by_two_own_turns, forecast.by_eleven_own_turns)
```

## What human games tell us

In one Division 1 game, seat three built a road, exchanged wheat for wood with seat one, exchanged ore for sheep with seat four, then settled. Across all 105 boards, 14 turns contained a paid road followed by the first completed domestic deal of the turn and then a point build. At least 23 turns contained multiple economic actions before the first completed domestic deal. This gives a reason to revisit the hand after a road and to value a deal by which purchase it enables. The public championship log records completed deals and their counterparties. It omits who proposed the exchange and which offers were refused. [Division 1 game](https://twosheep.io/replay/-NrpPa-bIkxIsZkWbC3W) · [Event recount](trade/replay-timing.json)

The STAC research league preserved some verified *directed proposals*. Five of 38 came after the first eligible turn decision. Four followed a verified paid road or development purchase. In three of those four, v7 would have passed on its first offer opportunity on the actual human position. These observations cover twelve boards across two published splits and include only offers with a usable hand, board and legal menu. Among 2,823 ordinary decisions v7 and v8 chose the same action on the recorded human histories. Road Building was legal on 35 menus and the new solver found zero certain card finishes on those menus. This archive measures decision coverage. Direct playing strength against people remains unmeasured. [Per-split counts and offer examples](human-replay.json) · [Replay against both production policies](human_replay.py)

On the seven held-out STAC boards, 17 of 18 human requests fit the protected pricing rule's exchange sizes. Only five would fund an immediate connected settlement or city. Of the other thirteen, twelve link to a verified acceptance. The next recorded action was a road six times, a development purchase three times, and ending the turn three times. With the full hand and partner menu at the actual proposal decision, the protected proposer matched both price and counterparty on one of the 18 requests. That gap gives the learned road and development scorer a specific job. [Request-level evidence](trade/RESULT.md)

## Trading for the next purchase

The default four-player v8 planner keeps the learned pricing selected by the v7 promotion study. If a protected offer funds a point build, the player keeps that offer. After the protected proposer passes, the learned scorer can price an exchange for a road or development card using resource scarcity, production and public evidence that the recipient can pay. V8 checks whether keeping the hand can win the game before it makes either offer. [Pricing implementation](../../../src/colonist_rl/planner/learned_trade.py) · [Promotion decision](../v7-trade-promotion/final-verdict.json)

On 384 fresh v7 boards with four focal seats each, learned pricing won 559 of 1,536 assignments and protected pricing won 449, a paired gain of +7.16 percentage points (95% whole-board interval +4.43 to +9.90). Against three protected v7 opponents the learned planner won 250/768 versus 177/768. Against one protected v7, an ore–wheat–sheep specialist and a port specialist it won 309/768 versus 272/768. Repricing the named settlement won 554/1,536. [Registered confirmation](../v7-trade-promotion/analysis/confirmation.json)

A second set of 256 fresh boards reproduced the pricing gain across all four seats. The original learned policy won 373/1,024 against 309/1,024 for protected pricing, +6.25 points (95% whole-board interval +3.22 to +9.28). A new rule for choosing a more willing recipient won 383/1,024. Its +0.98 points over learned missed the required two-point gain and its simultaneous 95% interval included zero. In a third study where all three opponents used learned pricing, the learned focal player won 92/384 and the protected player won 85/384 across 96 boards. The +1.82-point difference (95% interval −2.86 to +6.51) cleared the registered −4-point threshold for material deterioration. [Independent pricing replication](../v7-trade-promotion/partner-evaluation/confirmation/secondary-results.json) · [Recipient verdict](../v7-trade-promotion/final-verdict.json) · [All-learned opponents](../v7-trade-promotion/adoption/summary.json)

In the original 32-board v8 compatibility panel with those two opponent fields, the learned player won 13 and protected pricing won 11. It gained eight games and lost six. Partners accepted 77 of its 164 extra proposals. All 545 pricing decisions on the learned player's trajectories matched the upstream prices, and separate tests verified that v8 withheld an otherwise viable offer when it could win with Road Building. The small v8 sample is a compatibility check. [All 64 games and scorecard](pricing/README.md)

On 256 further boards, learned v8 won 88 games (34.38%) and protected-price v8 won 82 (32.03%). Learned pricing gained 33 wins and lost 27. The paired difference of +2.34 percentage points had a 95% interval of −3.52 to +8.20. The result leaves the size and direction of the pricing advantage on v8 uncertain. [Direct v8 comparison and game records](../v8-pricing-at-scale/README.md)

## When to make a second offer

**The standard dispatcher keeps one lookup per turn.** On 256 fresh independent boards protected-price v7 won 112 games. Reconsidering only after a pass and an economic move also won 112 (18 gained, 18 lost). Immediately retrying a different partner after a refusal won 102. The full second-window rule won 106. The earlier 256-board result had favored the full rule by twelve wins. Across both samples it won 226/512 versus 220/512, a paired gain of +1.17 percentage points with a 95% interval of −2.34 to +4.69. These results leave the alternative timings available for experiments. [Four-arm comparison, uncertainty and replication](trade/RESULT.md)

The abstention-only rule secured 154 additional acceptances, and a settlement or city followed 152 of those on the same turn. Even that frequent conversion produced zero net wins. All 36 accepted retries after a refusal were followed by a point build for the proposer. In 26 of those cases the recipient made a purchase on its next turn. These are observed sequences. Isolating the contribution of what the recipient gained requires a separate counterfactual. [Purchase and recipient outcomes](trade/RESULT.md)

One matched replay isolates the cost of a specific retry. On board 941360014, turn 57, seat three offered wood and ore for sheep after a refusal, settled vertex 44 for one point, and eventually lost to the recipient. Suppressing only that offer restored road 50, which immediately took Longest Road for two points. Seat three then won with ten, and the entire action trace matched the stock game. Later negotiation opportunities stayed enabled. This position gives the planner a concrete alternative to price before sending a trade. [Single-offer counterfactual and terminal scores](trade/selected-refusal.json)

### Transfer to v8

On 64 fresh boards the protected-price, once-per-turn v8 won 28 games. One more look after passing won 25, and the full second window won 29. A fourth player kept looking after each economic move until it found its first qualifying offer. It won 28. Taking a third or later look produced 16 offers and 11 acceptances. A settlement or city followed on all eleven accepted turns. A funded purchase is a useful mechanism check. These whole-game results still leave substantial uncertainty about which cadence is strongest. [Frozen transfer design](TRADE-TRANSFER.md) · [Paired transfer scores](trade-transfer.json)

On 48 other boards, all three opposing v8 players could also reopen negotiations at protected prices. The focal v8 won eight games with one lookup, ten with a second lookup after a pass, and thirteen with the full second window. The full rule gained six wins and lost one, for a paired difference of +10.42 percentage points with a 95% interval of 0.00 to +20.83. This field tests the consequence of the focal player's timing when the other seats have the same opportunity to negotiate. The learned-pricing study used a single window. A combined pricing-and-timing strength claim would require its own comparison. [All-four-player protocol](OPEN-TABLE.md) · [Scores](open-table.json) · [Game journal](open-table-games.jsonl.gz)

## The next planning decision

The most informative road positions are ones where both alternatives have a purpose. On two reconstructed boards the extra roads first took Longest Road, then defended it as a rival caught up. The alternative was saving wood and brick for a named, already-connected harbor while seeking the missing wheat or sheep. Compare those plans from the same public positions using identical opponent policies and matched chance schedules. Score the duration of the award, the first feasible settlement purchase, and the eventual winner. Include cases where the incumbent defended successfully as well as cases where a harbor remained empty. [Action-by-action award evidence](roads/harbor-forks.json)

For trading, the next comparison should value a named road, card purchase, or second exchange by the position it leaves on the following turn. The human deal that went from wheat to wood and ore to sheep before the settlement is a concrete test case. The separate large pricing study also gives a stronger control than protecting immediate point purchases alone. Test the same proposed changes at tables where every opponent can use the learned prices, and distinguish a cooperative partner's willingness to accept from the focal player's chance of winning. [Trading cases](trade/RESULT.md) · [Learned price baseline](pricing/README.md)

## Running the agent and reproducing the checks

```sh
uv run colonist-rl simulate --candidate planner --games 4
uv run colonist-rl simulate --candidate planner --planner-pricing protected --games 4
uv run colonist-rl simulate --candidate planner --planner-trade-timing after-abstention --games 4
uv run pytest -q tests/test_road_building_finish.py tests/test_trade_timing.py
```

The first command runs v8 with learned pricing and one offer window. The second selects protected pricing for the focal player. The timing option lets the planner reconsider an offer once after passing and then taking an economic action. Timing belongs to the simulator's offer dispatcher. Call `PlannerPolicy(road_building_finish=False)` in Python to recover the previous v7 move selector.

The original dispatcher reproduced all 64 full-game action and offer traces for the first 16 prespecified v7 boards across four timing rules, including winners, final scores and sent and accepted offers. To replay them, prepare the historical v8 checkout and its Python environment as described in the guide, then run `PYTHONPATH=src:. "$study_python" docs/experiments/v7-improvements/verify_trade_dispatch.py`. Replace the script with `human_replay.py` to rerun the STAC audit. [Historical setup](REPRODUCE.md) · [Dispatcher evidence](verified-trade-dispatch.json)

The first v8 integration checkout at `174dcc2a`, before the learned default landed, recorded 2,243 passing tests, four skips and six failures. All six failures reproduced on clean upstream `a691c401`. One legacy native-opponent audit expects an older value-player file, and five public-fact replay checks expect Catanatron `82aae93a`. The repo pins `ecf93118` for these games. The finisher, pricing, timing, arrival forecast and simulator entry-point tests passed. The original research workspace recorded 2,287 passes, four skips and those same six failures.
