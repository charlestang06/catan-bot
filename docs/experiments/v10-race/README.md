# Can V9 buy the winning point before a rival finishes?

V9's late-game spending forecast gives credit for points, production and a finish before an estimated rival deadline. This experiment gives a small set of close-to-ten purchases a second evaluation. The outcome for each sampled future is whether the focal seat finishes by its next own turn, ahead of all three rivals.

Both candidates start with the pinned V9 decision on a rolled turn at seven, eight or nine points. The menu must include an affordable development card. The candidates compare the incumbent with buying the card and, when legal, a settlement or city. They keep V9's target for its preferred purchase kind and use the highest-production legal target for each alternate building kind. Holding enters the comparison when it was V9's decision. Road, maritime exchange and development-card plays can serve as the incumbent's next move in the real game. The override applies only when the incumbent chose a development purchase, building or end turn, and V9's verified same-turn finishes take priority.

Twelve public-information scenarios share rival hand estimates, development-card allocations and rolls across candidate first moves. The projection pays for the move, updates building production and ports, then visits the three rivals and the focal seat in order. A rival can claim Largest Army with a held Knight, finance a winning point build through a port or the bank, or buy a blind point when one card would win. The draw decision precedes revealing the face. An earlier rival win ends the focal seat's chance in that scenario. A new first move must gain at least two of the twelve sampled finishes. [Policy](../../../src/colonist_rl/planner/v10_race.py)

* `v10-race` projects each rival's opportunity to finish.
* `v10-race-solo` makes the intervening rivals pass and shares the same dice, market rules in the real game, root choices and override margin.

## Controlled decision

The test supplies a nine-point hand that can buy one development card and a nine-point rival with a settlement and exactly enough wheat and ore to upgrade it. There is no income in the constructed position. Buying immediately wins in the two sampled futures where the first card is a victory point. If the focal player waits, the rival can reach ten in all twelve before the focal player acts. Repeating the comparison with the rival at seven points removes its winning upgrade. Both moves then get two finishes and the policy keeps the incumbent. The solo version also keeps the incumbent in the nine-point case. With five VP cards in the 25-card deck, the exact chance of an immediate winning draw is 20%. The twelve samples supply a decision estimate. [Reproducible decision tests](../../../tests/test_v10_race.py)

| Controlled trial | Buy now | Wait | Selected action with V9 proposing wait |
| --- | ---: | ---: | --- |
| Rival can fund a winning city | 2/12 | 0/12 | Buy |
| Same rival, two fewer public points | 2/12 | 2/12 | Wait |
| Winning-city position, solo control | 2/12 | 2/12 | Wait |

## Interpretation

This is a one-rotation approximation. It allows a single funded point build per purchase opportunity plus a possible Army award. It omits ordinary intervening rival construction, player trades, robber steals, and action-card effects beyond the Knight award. Rival resource samples respect each seat's own public hand bounds but are drawn separately, so their joint bank consistency is approximate. The full games use the production evaluator and multi-offer market. The controlled check tests how the agent reasons about a deadline. Population strength and actual intervention frequency come from the [shared V10 study](../v10/README.md).
