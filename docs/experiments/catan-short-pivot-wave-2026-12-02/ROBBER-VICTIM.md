# Robber victim selection on the planner's tile

The exploratory result suggested that victim choice accounted for most
robber changes. Its exact policy was unavailable locally, so this
confirmation tested a reconstruction and froze it at `c86a26ea`.
The rule applies to a focal robber menu with at least two exact legal
steals on the tile selected by guarded raw. It requires a score margin of
.10 over the parent victim. A move without a victim and every tile choice
remain with the parent.

The actor values a stolen card at one if it completes the closest
geometrically available city or settlement recipe, and at .25 if it
reduces a two-card deficit to one. It averages that value using the
observer's resource belief marginals, constrained by public hand totals,
bounds, and supply. It then adds .06 per visible rival VP, up to .20 for
the rival's pips after blocking the tile, and .15 from eight visible VP.
A final term estimates how often the card breaks every currently funded
city or settlement recipe in up to 96 bounded hand compositions, weighted
by `.50 + visible VP / win target`. The belief means and bounded
composition shares are model estimates. The actor sees the focal
observation and the original legal menu.

Both arms played all four seats on the same 12 boards, 169196000–169196011,
at three-heuristic and heuristic/finish/expansion tables. Setup and
every other choice used the same raw policies. The corrected standard
engine disabled domestic offers. Each board and seat shared one chance
tape across the two arms and lineups, including the starting development
deck order and keyed dice and steals.

On the first eight boards, each table supplied at most one mechanism
root from its first seat in ascending order with a change. At that
seat's first changed decision, the branches forced the exact two
different victims and used guarded raw thereafter. Two fresh paired
futures reused the live root's hidden state for simulator labels. They
scored the actual stolen card, newly funded city or settlement, actual
focal points through the end of the next own turn, and whether any rival
tied for the lead at the root scored before that next own turn.

## Full games

All 192 games resolved. The mixed table gained four focal wins with zero
losses, on four distinct boards. The three-heuristic estimate was one
additional win with a wider interval around zero.

| Opponents | Wins raw / victim | Gains / losses | Win difference, 95% board interval | Final VP raw / victim | VP difference, 95% board interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three heuristics | 17 / 48 · 18 / 48 | 4 / 3 | +2.08 pp [−10.42, +12.50] | 7.625 / 7.813 | +.188 [−.208, +.583] |
| Heuristic, finish, expansion | 12 / 48 · 16 / 48 | 4 / 0 | +8.33 pp [+2.08, +14.58] | 6.875 / 7.250 | +.375 [+.063, +.688] |

The heuristic treatment changed 44 of 239 scored multi-victim menus in
21 games. The mixed treatment changed 48 of 228 in 31 games. Across both
tables, 71 of 92 overrides selected a rival with higher visible VP and
47 improved estimated access to the focal point recipe. Every direct
override kept the original tile. The 44 unchanged game pairs matched
their exact baseline action traces and outcomes.

The paired interaction across tables was +6.25 points for mixed minus
heuristic [−8.33, +22.92]. The positive mixed result comes from this
one 12-board panel. The data leave the difference by table uncertain.

## Mechanism replays

Fifteen of the 16 scheduled roots were available. The two continuations
at each saved root shared its realized starting hands and deck. The
stolen resource differed on 23 of 30 paired futures.

| Outcome | Heuristic raw / victim, 14 futures | Mixed raw / victim, 16 futures |
| --- | ---: | ---: |
| Stolen card newly funds a city or settlement | 0 / 4 | 0 / 2 |
| Focal builds a city or settlement by next own turn end | 5 / 8 | 5 / 7 |
| Focal gains a point by next own turn end | 6 / 11 | 7 / 10 |
| Root rival leader scores before next own turn | 3 / 4 | 4 / 3 |
| Root rival leader wins before next own turn | 0 / 0 | 1 / 1 |

These replays estimate effects at selected disagreements. The two futures
from one root share the starting resource and development-card
realization. Own scoring rose in these branches, while the rival scoring
and win counts were unchanged across tables combined.

- On heuristic board 169196000 in seat 1, the robber still blocked tile
  8. One replay stole wood from seat 2 where raw stole wheat from seat 0.
  The wood funded a settlement immediately. The focal player scored in
  the victim branch through the next own turn.
- On mixed board 169196002 in seat 1, both replays switched from ore to
  wheat while keeping tile 3. A rival leader scored before the next focal
  turn in both raw futures and in neither victim future.
  This was also one of the four mixed-table win gains in the full
  matches.

## Reproduction

The ignored `runs/short-pivot-wave/robber/` archive holds the frozen
protocol, 12 board packets, every exact override and score, all saved
branch roots and outcomes, and the paired result summary. Verification
recomputed the summaries and packet hashes, matched 288 full-game dice
prefixes, and reproduced all 15 saved decisions and the immediate funding
labels on each branch. The focused planner, simulator, and belief tests
passed 101 tests. Ruff passed. The current default remains unchanged.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.robber_victim_study --workers 2 --out NEW_DIR
```
