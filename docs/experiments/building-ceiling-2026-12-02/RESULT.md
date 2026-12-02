# Building-point ceiling and development purchases

The ceiling-of-nine rule changed **one of 246 eligible held-out menus**
across 64 assignments on 16 boards (0.4%). It replaced settlement 49 with
BUY on board 169370213, seat 2, against the mixed lineup. The upper bound
from buildings alone was nine, the player had no known VP card or award,
and the two remaining reachable sites were adjacent. Buying, building and
holding each went 0–2 in the same futures. The paired win difference was
zero on this board, and there was only one eligible board for estimating
the rule's effect. The study provides no evidence of a win-rate gain.

## Other held-out menus

The upper bound allowed ten or more in 245 menus. Of those, 69 offered an
immediate point route as well as legal BUY and END. Replaying the first
such menu per assignment gave 37 roots across 15 boards and 74 matched
futures. Buying won 36, building won 34, and holding won 25.

| Paired contrast | Win difference | 95% whole-board bootstrap interval |
| --- | ---: | ---: |
| Buy minus hold | +14.9 pp | +5.3 to +25.8 pp |
| Build minus hold | +12.2 pp | +2.9 to +22.1 pp |
| Buy minus build | +2.7 pp | −4.8 to +9.8 pp |

These contrasts describe the sampled roots with an unresolved expansion
race. Building first was followed by a same-turn purchase in 18 of 74
futures. There were 17 direct and 20 bank-trade/build routes. Buy versus
build was 15 versus 14 wins in 28 heuristic-table futures and 21 versus 20
in 46 mixed-table futures. In the separate buy/hold menus with no immediate
point route, both arms won 49 of 98 futures.

The ceiling relaxes road inventory and future rival obstruction. A
player can face a severe expansion race while the upper bound still
allows ten. The intervention also samples only two futures per captured
root, with fixed hidden holdings and shared remaining-deck permutations.
The results describe one-time changes at planner-generated menus.

## Development and smoke

The frozen rule had no opportunities to change the planner in development.
Across 32 board/seat assignments, the audit found 113 buy/hold menus,
including 33 with a funded city or settlement route. All 113 had a total
upper bound of at least ten after crediting the player's own known VP cards
and current awards.

One natural development position illustrates why known points matter.
On board 169370106, seat 0, the building-only bound was nine, and the
player already held one VP card. The planner chose a settlement at the
first captured three-way menu. Building first and buying first each won
both matched futures. Holding won one. Crediting the existing VP card raises the upper bound
to ten and leaves the expansion race unresolved.

The excluded smoke captured one root with a total bound of exactly nine.
Its building bound was eight and the player already held one VP card.
There was no immediate point-build route, and the incumbent already chose
BUY. Buying won zero of two continuations and holding won one of two.
The smoke cannot estimate the effect of changing the incumbent.

## Provenance

Base revision `50ee89dd5f5f89e4fa4ce72a6ffddd2e2e7cdf9d`. The two formal
panels used a frozen package copy including the workspace simulator
changes. The corrected Catanatron engine revision was
`ecf931181b9a65bb4116a2153fb78c16f1438e00`.
The [protocol](PROTOCOL.md) records the board ranges, bound and interventions.
The [source archive](../../../runs/building-ceiling-2026-12-02/source.tar.gz)
includes the exact code and lockfile. Each panel's `source.json` records
its package, runner, and helper digests, and each summary binds its journal.

- [Development summary](../../../runs/building-ceiling-2026-12-02/development/summary.json)
- [Held-out summary](../../../runs/building-ceiling-2026-12-02/holdout/summary.json)
- [Held-out case journal](../../../runs/building-ceiling-2026-12-02/holdout/cases.jsonl)
