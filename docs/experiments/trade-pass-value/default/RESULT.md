# Trading on the published v6 planner

## The merge decision

**Learned pricing improved v6’s win rate in the independent replication. The pass rule cost two wins.** Across the two confirmation blocks, learned pricing won 283/768 games (36.85%), the pass rule won 277 (36.07%), and protected v6 won 218 (28.39%). Adding the learned offers gained **8.46 percentage points [4.82, 11.98]**. Withholding some learned offers changed the win rate by **−0.78 points [−1.95, +0.39]**. [Combined results](combined/summary.json)

The learned scorer supplements protected v6 pricing with offers that can fund a road or development card. Its original 64-board confirmation interval had a lower endpoint of exactly zero. Promotion required a lower endpoint strictly above zero. The 128-board replication met its positive-direction requirement with an interval entirely above zero. Learned pricing is a candidate for opt-in use. The additional pass rule missed the pilot and original confirmation criteria and also trailed learned pricing in replication. [Prospective criteria](protocol.json) · [Replication rule](replication-protocol.json)

| Block | Boards | Games per policy | Protected wins | Learned wins | With pass rule | Learned minus protected, pp [95% interval] | Pass rule minus learned, pp [95% interval] |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Pilot | 16 | 64 | 23 | 30 | 29 | +10.94 [−1.56, +21.88] | −1.56 [−6.25, +3.13] |
| Original confirmation | 64 | 256 | 78 | 96 | 92 | +7.03 [0.00, +13.28] | −1.56 [−4.30, +1.17] |
| Independent replication | 128 | 512 | 140 | 187 | 185 | +9.18 [+5.08, +13.28] | −0.39 [−1.56, +0.78] |
| Two confirmation blocks combined | 192 | 768 | 218 | 283 | 277 | +8.46 [+4.82, +11.98] | −0.78 [−1.95, +0.39] |

In the combined data, 142 matched assignments were won only by learned pricing and 77 only by protected v6. In the comparison between the two learned policies, nine assignments were won only with the pass rule and 15 only when all eligible learned offers were sent. Against three v6 opponents, learned won 132/384 and protected v6 won 99/384, a gain of +8.59 points [+3.91, +13.28]. Against v6 and the two specialists the counts were 151 and 119, a gain of +8.33 [+2.86, +13.54]. The learned improvement by first through fourth seat was +6.77, +11.46, +3.65 and +11.98 points. [Pilot](pilot/summary.json) · [Original confirmation](confirmation/summary.json) · [Replication](replication/summary.json) · [Combined seat and opponent results](combined/summary.json)

## What the planner actually traded

The learned scorer and protected v6 reached a different first offer in 763 of 768 assignments. In 415 games the recipient accepted that first extra offer. The proposer then made a paid purchase on the same turn in 375 games, buying a development card first in 193 and building a road first in 179. The other three first purchases were two cities and a settlement. The proposer eventually won 163 of the 415 assignments with learned pricing and 115 with protected v6. In the 348 games where the first additional offer was declined, the corresponding win counts were 118 and 101. Continued play uses each arm’s assigned trade policy, so later exchanges and native reactions to refusals can also affect these wins. [First-difference breakdown](combined/first-outcomes.json)

On board 199107000, seat three held three brick, one sheep and one wheat. At turn eight, learned pricing offered seat four one brick for one ore. The recipient accepted, and seat three immediately bought a development card. Protected v6 ended the turn holding its original hand. Seat four made no purchase on the following turn on either path. Seat three eventually won in both games. This was the first confirmation game in frozen board and seat order in which the recipient accepted the first additional offer. [Offer-time observation, actual replies and next-turn actions](confirmation/first-accepted-learned.json)

The first veto in that order occurred on board 199107001, at turn 89. Seat four was on six points and held three wheat and one wood. Learned pricing offered the eight-point leader, seat one, a wheat for a brick. The model estimated that sending would cost the proposer 0.31 percentage points of win probability and gain the recipient 0.87 points, so it withheld the offer. When the learned scorer sent it, seat one declined. Seat one built road 32 on its next turn and went on to win both games. An instrumented replay reproduced the two uninstrumented terminal traces. Independently applying the model slopes to the captured feature vector reproduced both predictions. [Withheld offer, model calculation and reply](confirmation/first-decision.json)

## Cost of the extra proposals

| Native v6 policy, combined confirmations | Proposal windows | Offers sent | Accepted | Proposal median / p95, ms |
| --- | ---: | ---: | ---: | ---: |
| Protected v6 | 13,384 | 1,950 | 1,361 | 0.26 / 8.16 |
| Learned | 13,422 | 6,386 | 3,680 | 0.69 / 12.70 |
| Learned with pass rule | 13,401 | 6,189 | 3,581 | 0.83 / 14.30 |

The pass model withheld 188 of the 4,466 fallback offers it considered (4.21%). It changed at least one offer in 164 assignments. The other 604 matched learned pricing through the terminal action. On the changed paths 91 recipients accepted the first vetoed offer when it was sent. Native wall-clock timings cover actual decisions at both easy and hard windows under each policy’s encountered game states. [Latency and trace counts](combined/summary.json) · [Per-game replication records](replication/cases.jsonl.gz)

## What was held fixed

The tested default is the published `public-planner-v6` at `06916b52`. All three policies use its ordinary decision code, opening, finish proofs, protected proposals, receiver and native random tie breaks. Each board has four distinct seat assignments with matched decks, dice, theft randomness and clockwise opponents across policies. Half the boards use three v6 rivals. Half use one v6 rival, one ore–wheat–sheep specialist and one port specialist. All wins come from played terminal games. Each interval resamples whole physical boards 20,000 times and retains all four assigned seats. The pooled estimate combines the original 64 and separately registered 128 confirmation boards. [Frozen protocol](../protocol.json) · [Exact source and running instructions](REPRODUCE.md)

The independent archive verification recovered all win counts and intervals and checked the 209 deployment layouts against the 377 other archived study layouts, including smoke and pilot boards. It rescored two saved smoke vetoes and ten pilot vetoes. The prespecified sparse view capture happened to store zero vetoes on the confirmation blocks. Two separate instrumented replays then recovered the first actual veto on each block, reproduced its captured features and both terminal paths, and checked its scores against an independent weighted sum. On the replication example, the model withheld a wood-for-ore offer. The recipient declined when it was sent and won under either policy. [Paired recomputation](combined/verification.json) · [First replication veto](replication/first-decision.json)
