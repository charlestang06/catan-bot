# Could another road keep two settlements open?

On 64 completed four-player games, v8 made 338 voluntary paid road purchases. At **23 purchases on 16 boards**, a legal edge could open a new settlement site while preserving a different, already connected site after the first settlement. V8 chose a qualifying edge 11 times. At the other **12 decisions on eight boards**, it chose an edge without this property. At every one of the 12, its hand lacked the cards to buy even the first settlement directly after paying for the road. [Scored counts and first examples](summary.json) · [Frozen definition](PROTOCOL.md)

| Opponents | Completed boards | Focal paid road purchases | Pair available, menus / boards | Stock chose a pair, menus / boards | Stock chose a different edge, menus / boards |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three learned-price v8 peers | 32 | 155 | 10 / 8 | 6 / 5 | 4 / 3 |
| One learned-price v8, ore–wheat–sheep and port specialists | 32 | 183 | 13 / 8 | 5 / 5 | 8 / 5 |
| Both fields | 64 | 338 | 23 / 16 | 11 / 10 | 12 / 8 |

The first peer example was on board **998941000**, seat 0, table turn 38. V8 had two points, three settlement pieces, four wood, three brick, two ore and neither sheep nor wheat. It placed edge **15**. Edge **34** was also legal. Buying that edge would newly connect **vertex 24**. After a hypothetical settlement on 24, the already connected **vertex 12** would still satisfy the distance rule. No rival then had a connected legal placement on or adjacent to 24, and none would have such a placement against 12 after 24 was built. This checks visible rival access at the decision. Later roads and new resources can change the race. [All legal edges, hand and vertex pairs](summary.json)

Across all 23 opportunities, only one hand could directly fund the road and first settlement, and none could fund the road and both settlements. On 22 of the 23 the focal player had fewer than nine points. All 12 cases where stock chose a different edge offered at least one pair with both vertices free of immediate rival-network denial. The funding measure excludes maritime exchanges, offers and future rolls. A useful next comparison would fork the stock road and the alternative edge on these public positions, let v8 continue trading and buying, and observe which sites it actually reaches and who wins. These 64 games characterize how often that comparison is possible. [Complete road journals and terminal results](games.jsonl.gz)

## Reproduction

Use the dependencies locked with released v8 at `bfc19a90`. The published schedule has eight boards per field and focal seat, 64 distinct physical layouts, and no overlap with 1,659 previously checked layouts. The focal policy executes its ordinary move and the diagnostic reads the same observation after move selection. Each record holds the immutable edge/vertex IDs and observed direct funding. The [runner](audit.py) checks native legal actions, public offers, terminal winner and all four scores. The opportunity test requires a road piece and two settlement pieces. It excludes setup, free-road placement and response menus.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
study=docs/experiments/v8-expansion-choice/road-opportunities/audit.py
.venv/bin/python "$study" score
.venv/bin/python "$study" replay
.venv/bin/python "$study" play --workers 4
```

Two complete 64-game runs produced the same compressed-journal SHA-256, `65f49ca8ab4770bd3a3bcd82870298baedf6ffef87ac3a6799b0bbfeac2f7ddb`. The first board in each field reproduced its full public action-and-offer hash, winner and four final scores in the uninstrumented stock arena. A separate count from the journal reproduced the menu and board totals. The initial and published runners differ only by removal of a lint annotation on the arena import. Their schedules and protocol hashes agree. [Original registration](preregistration.json) · [Published source and board identities](freeze.json)
