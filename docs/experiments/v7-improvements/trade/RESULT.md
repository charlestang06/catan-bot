# When should v7 reopen a trade?

**Keep v7's single offer window as the default.** On 256 fresh matched boards v7 won 112 games. Allowing a second check after abstaining and changing the position also won 112. Retrying with a different partner after a refusal won 102 and the full second-window rule won 106. Every one of the 1,024 games reached a verified terminal winner. The primary rule missed the preregistered threshold for starting the reserved confirmation. [Terminal journal](games.jsonl.gz) · [Score and uncertainty](summary.json)

| Policy | Focal wins / 256 | Gained / lost versus v7 | Win-rate difference in percentage points, paired 95% interval | Mean capped VP | Accepted extra offers / sent |
| --- | ---: | ---: | ---: | ---: | ---: |
| V7 | 112 | — | — | 8.141 | — |
| After abstention and change | 112 | 18 / 18 | 0.00 [−4.69, +4.69] | 8.180 | 154 / 234 |
| After refusal | 102 | 5 / 15 | −3.91 [−7.42, −0.78] | 8.098 | 36 / 126 |
| Full second window | 106 | 17 / 23 | −2.34 [−7.03, +2.34] | 8.168 | 197 / 366 |

The primary paired exact test gave p = 1.00. The refusal-only comparison gave p = 0.041 and the full rule gave p = 0.430. The latter two comparisons are secondary and unadjusted for multiplicity. After-abstention changed 161 complete public trajectories and 139 final score vectors. Its paired change in mean capped VP was +0.039 [−0.094, +0.176]. Six of the ten net losses for the refusal-only arm came against the three v5 peers. [Scoring code](analyze.py) · [All field estimates](summary.json)

| Opponent field, 64 boards each | V7 wins | After abstention | After refusal | Full second window |
| --- | ---: | ---: | ---: | ---: |
| Ordinary hybrid | 31 | 31 | 29 | 31 |
| Hybrid with a late-leader premium | 31 | 28 | 30 | 29 |
| Three v5 peers | 19 | 19 | 13 | 14 |
| Mixed expansion, finish and heuristic | 31 | 34 | 30 | 32 |

The full rule gained 12 wins on the previous 256-board confirmation and lost six on this independent repeat. Across those two equal-size studies it won 226/512 against 220/512. The paired win difference was +1.17 percentage points [−2.34, +4.69], 44 gains and 38 losses, exact p = 0.581. Mean capped VP increased by 0.115 [0.004, 0.229], a secondary result relevant to a points-based tournament format. Both samples contain simulator opponents with the original proposal cadence. Reliable wins against tournament players remain unmeasured. [Cross-panel estimate](replication.json) · [Replication design](REPLICATION.md)

## What the additional offers bought

Of 154 accepted second offers after an abstention, 152 were followed by a same-turn city or settlement. The recipient bought something on its next turn in 97 cases. Thirty-six second offers were accepted after a refusal in the refusal-only arm. The next trade policy should value the opponent's continuation as well as the focal road, site, or purchase. [Offer-level outcomes](games.jsonl.gz)

On mixed board 941360007, seat 1 made a maritime trade, then gave seat 0 a brick and a sheep for wood and settled its only legal vertex, 47. The single-window policy ended the turn after the maritime trade. A selected deterministic counterfactual suppressed only that second offer on this board. Every subsequent action and offer matched the original single-window game exactly, including its final score vector [7, 7, 6, 10] in seat order. The retry arm ended [10, 5, 3, 6]. Later retry opportunities remained enabled on the counterfactual path and yielded zero additional offers. This isolates the effect of the one offer for this board and chance sequence. [Matched turns, legal sites and scores](case-traces.json) · [Single-offer intervention](selected-refusal.json) · [Counterfactual replay](selected_refusal.py)

The two abstention rechecks followed by a road instead of a settlement or city each bought access to at least one legal settlement. Both agents then claimed Longest Road for two points using the very same edge v7 took without the trade. They do not estimate the win rate of implementing it. [Turn reconstruction and full-game digest checks](trace_cases.py) · [Paired traces](case-traces.json)

## What the tournament replays show

In 105 Season 35 Division 1 games, players completed 1,366 domestic trades on 1,089 post-roll turns. On 88 of those turns the active player had already built, bought a development card, exchanged with the bank or a port, or played Monopoly before the first completed domestic trade. It omits proposed prices that failed and which player initiated a negotiation. [Replay counts and examples](replay-timing.json) · [Recount script](recount_replays.py)

Fourteen turns had a paid road, then the first completed domestic deal, then a settlement or city. On roll 15 of game `-NrpPa-bIkxIsZkWbC3W`, seat 3 built a road, gave seat 1 wheat for wood, gave seat 4 ore for sheep, and settled. A scheduler that spends its second check on the first material action can miss the later opportunity. [Public event sequences](replay-timing.json)

The smaller STAC research league records genuine directed offers and acting-player observations. In its seven held-out four-player games, 17 of 18 directed human proposals used a price shape v7 can already express. Only five of the 18 held-out requests would immediately fund a connected settlement or city, a condition v7 requires before proposing. A proposal policy can work backward from a particular road or development purchase and check its continuation against these observed sequences. [Native replay comparison](observed-prices.json) · [Reproduction code](observed_prices.py)

## How the comparison works

The 256 boards are new. Each board has one focal seat, four policies, and common board layout, initial deck and turn-indexed dice across the four alternatives. Every rule stops after its second check, including an unsuccessful check. [Frozen primary design](PROTOCOL.md) · [Source and schedule receipt](freeze.json) · [Reproduction](REPRODUCE.md)

The production dispatcher reproduced all 64 full-game action and offer traces on the first 16 boards, four modes per board, with the Road Building finish extension disabled to isolate proposal timing. Terminal scores, winners and the number of sent and accepted focal offers also matched. [Production parity records](../verified-trade-dispatch.json) · [Direct dispatcher replay](../verify_trade_dispatch.py)
