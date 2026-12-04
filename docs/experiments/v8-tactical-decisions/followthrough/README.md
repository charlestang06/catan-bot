# Does remembering a road's destination change what v8 builds?

Two players choose exactly the same award-winning edge. One then continues with its ordinary decision state. The other passes the named settlement and remaining route to v8's existing expansion planner. Both can still trade, change course when the site closes, or take an immediate win. The first differing decision must come after the shared road. [Implementation](study.py) · [Criteria fixed before the independent results](PROTOCOL.md)

On the two previously known boards, remembering the site left both original game histories identical. Both players won both games and neither reached its named settlement. Each pair shared the deck, dice and theft randomness through the same initial road. [Known positions and summaries](known-summary.json) · [Paired actions and subsequent settlements](known-games.jsonl.gz)

On the four independent positions selected by schedule order, remembering the destination produced **identical subsequent actions and offers on all twelve paired continuations**. Both players won three of the four original games and three of eight alternate continuations. On 811303031 the player instead built adjacent settlement 52, closing the intended site 51 in every continuation. [Independent results](independent-summary.json) · [Settlement histories by board and continuation](independent-games.jsonl.gz)

| Paired comparison | Distinct positions | Continuations | Later play changed | Named sites, ordinary / remembered | Wins, ordinary / remembered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Known positions, original dice | 2 | 2 | 0 | 0 / 0 | 2 / 2 |
| Known positions, new dice and steals | Same 2 | 4 | 1 | 0 / 1 | 2 / 2 |
| Independent positions, original dice | 4 | 4 | 0 | 0 / 0 | 3 / 3 |
| Independent positions, new dice and steals | Same 4 | 8 | 0 | 2 / 2 | 3 / 3 |

## Why the planner skipped an affordable destination

On independent board 811303033, the handoff replaced site 40 with site 48 and remaining road 65 on turn 46. The planner retained that target until it won on turn 86. After that city raised the player to seven points, v8's late-game guard only allowed the destination to override stock if it could already settle there. The target stayed in memory and the competition between two affordable purchases went unpriced. [Trace of the planner's decisions](trace-site.json) · [Action priority in v8](../../../../src/colonist_rl/planner/policy.py) · [Late-game destination rule](../../../../src/colonist_rl/planner/destination_followthrough.py)

We then forced the two legal purchases at the turn-58 decision, holding the prior game, deck and chance tape fixed. Either sequence took the focal seat from six to seven points on the same turn. This is one decision position. [Exact two-purchase branches, scores and winners](city-or-site.json) · [Runnable counterfactual](city_or_site.py)

The new chances at one position share a board and a decision. A target reached more often demonstrates that the planning handoff worked. The recorded focal winner shows whether it helped in that particular continuation.
