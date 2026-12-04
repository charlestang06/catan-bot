# Does starting with a cheaper offer improve V9?

**Negotiated pricing paid about 5% less per card. Its effect on winning remains uncertain.** The new player won 198 of 512 matched games (38.67%) and the established dynamic player won 186 (36.33%). It turned 35 losses into wins and 23 wins into losses, a gain of **12 wins, or 2.34 percentage points**. The paired 95% interval was **−0.59 to +5.27 points**, with an exact two-sided *p* of 0.148. Direct pricing remains the default. Negotiated pricing is available on the classic V9 planner as an opt-in strategy. [Results](results.json) · [Game-level evidence](games.jsonl.gz)

Five boards had supplied development examples. Removing them left **195 versus 184 wins on 507 boards**, a gain of 2.17 points (95% interval −0.59 to +4.93). These boards came from the previously published dynamic-player panel. Performance on fresh boards remains an open question. [Registered protocol](PROTOCOL.md)

Both arms used the same frozen V9 release to isolate the price decision. A separate update to how V9 tracks the remaining development cards landed after the experiment began. The win-rate figures here apply to the frozen release. The historical runner reproduces both settlement rules and can replay a second price with the exact same sellers. For new comparisons of the installed player, the shared research runner accepts `v9-direct-price` and `v9-negotiated`. [Source identities](results.json) · [Shared research runner](../../v9-research.md)

To play in the simulator, run `uv run colonist-rl simulate --candidate v9-negotiated --games 1`. To put the two pricing policies at the same table, add `--baseline v9-direct-price`. For a matched comparison in the shared research runner, use `v9-negotiated` and `v9-direct-price` as the two arms and give them the same opponents. Both use classic V9 for ordinary moves and incoming replies. The current no-flag player also changes robber and economic decisions. In desktop Practice, use `./integrations/jsettlers/play.sh --negotiated-pricing` or `--dynamic-v1` to select the corresponding classic player. [Simulator options](../dynamic-trading/PLAY.md) · [Desktop instructions](../../../integrations/jsettlers/README.md)

## How opening prices changed

When the established player wants to pay two resources for one, the new player considers opening with one resource from that basket. It compares the possible saving with the extra submission it may need after a refusal. It can pay the premium immediately, choose a narrower audience for the cheaper offer, or return with a higher price. Both players can submit up to three offers on their own turn.

| First submitted offer on a focal turn | Established pricing | Negotiated pricing |
| --- | ---: | ---: |
| Turns with at least one offer | 5,965 | 5,927 |
| Offered two cards for one | 1,468 (24.61%) | 627 (10.58%) |
| Two-for-one opening settled | 775 of 1,468 (52.79%) | 207 of 627 (33.01%) |
| Offered one card for one | 3,701 (62.05%) | 4,486 (75.69%) |
| One-for-one opening settled | 1,888 of 3,701 (51.01%) | 2,168 of 4,486 (48.33%) |

The share of offer-bearing turns that opened two-for-one fell **14.03 percentage points**, a **57.0% relative reduction** (paired 95% interval for the absolute change −15.06 to −13.03 points). The two policies reached different positions and chose different offers. A direct replay at the same position helps explain where the savings came from. [Opening counts and intervals](results.json)

## Could the same seller have taken less?

The evaluator checked all 4,486 actual one-for-one openings from the new player. In **826 positions** the established player, given the same turn, hand and policy history, would have offered two cards for the identical requested card. The evaluator asked copies of the actual recipients' policies about that higher price with the established player's audience, then applied the same settlement rule. The live game proceeded with the cheaper offer.

| At those 826 positions | Higher price would fill | Higher price would fail |
| --- | ---: | ---: |
| Actual cheaper offer filled | 307 | 5 |
| Actual cheaper offer was refused | 254 | 260 |

The cheaper opening secured the requested card in **312** positions. At **307** both prices would fill, so the buyer kept one card by opening cheaper. In **232** the very same seller would accept both prices, and the card actually paid was one of the two in the higher basket. The other 75 involved a different seller at the higher price. The comparison measures the immediate exchange at a fixed position. The two full-game arms measure the consequences across turns. [Per-offer evidence](games.jsonl.gz)

**Every one of the 514 refused cheap openings in this comparison was followed by a two-card offer for the same requested card before the simulator position changed.** Of those, 278 filled. This recovered the resource in all 254 cases where the established player's original higher quote would have filled. A retry can reach a different seller or use different two-card terms. [Retry and recovery counts](results.json)

On board **497620007**, outside the five development examples, seat 1 needed ore on turn 39. Seat 0 accepted wheat for ore, making a city legal. From that same position seat 0 also accepted the established player's proposed sheep **and** wheat for ore. The cheaper price kept the sheep. Another replay shows a seller refusing every legal one-card payment where the new player correctly offered two immediately. In desktop Practice, the server recorded a seller refusing one brick for wood, then accepting two bricks on the same turn. [Two original decision positions](positions/README.md) · [Native server replay](native/README.md)

## What happened to the player's economy?

| Focal outcome across 512 games | Established pricing | Negotiated pricing |
| --- | ---: | ---: |
| Outgoing deals completed | 4,618 | 4,552 |
| Resource cards paid on those deals | 6,230 | 5,812 |
| Resource cards received | 4,973 | 4,882 |
| Cards paid per card received | 1.253 | 1.190 |
| Second or third offers completed | 1,729 | 1,953 |
| Outgoing deals that made a new purchase kind legal | 2,656 | 2,647 |
| Purchases as the next ordinary action after an outgoing deal | 2,148 | 2,151 |
| Construction or development-card actions | 8,590 | 8,644 |
| Bank or port exchanges | 1,536 | 1,509 |

The price per acquired card fell **4.97%**, an absolute reduction of 0.062 cards (paired 95% interval 0.050 to 0.074). Across their separate trajectories the new players paid 418 fewer cards and acquired 91 fewer on outgoing deals. Construction and card actions averaged 16.88 versus 16.78 per game, a difference of +0.11 (95% interval −0.07 to +0.28). Final victory points averaged 7.96 versus 7.92, a difference of +0.04 (−0.06 to +0.14). Construction includes setup placements and free roads. [Economic outcomes and purchase types](results.json)

## Who was at the table?

| Other three players | Matched boards | Established wins | Negotiated wins | Difference, percentage points (95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Released V9 | 128 | 44 | 45 | +0.78 (−3.91 to +5.47) |
| Dynamic V9 | 128 | 27 | 32 | +3.91 (−0.78 to +9.38) |
| Tournament-trained players | 128 | 68 | 71 | +2.34 (−3.91 to +8.59) |
| Mixed V9 and two V8 players | 128 | 47 | 50 | +2.34 (−3.91 to +8.59) |

The new player gained six wins among the 256 boards played under first-accept rules and six under proposer-choice rules. These subgroup estimates are exploratory. All 1,024 primary games reached an official winner. [Field and settlement results](results.json)

Negotiated pricing averaged 21.2 ms per quote decision during the challenger run. The archived direct-price run averaged 27.0 ms. Different host loads and game paths prevent a controlled speed comparison. [Timing records](results.json)

The experiment used 512 complete archived control games and 512 new challenger games. Only the focal player's outgoing pricer changed. Opponents, ordinary actions, incoming responses, board, seat, development deck and chance streams matched the registered assignment in each pair. Dice matched on all **31,529 shared roll turns**. Eight additional control replays covered all four fields and both settlement rules. They reproduced every action digest, trade journal, per-seat statistic and final outcome using the extended price-history ledger. The published archive includes those eight checks and all 512 challenger games. [Control game archive](../dynamic-market-arena/games.jsonl.gz) · [Protocol](PROTOCOL.md) · [Reproduce or re-score](REPRODUCE.md)
