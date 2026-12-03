# One complete Season 35 Division 1 opening

**Both ports on NoisePond's opening road survived the draft, and NoisePond later settled the 2:1 sheep port.** From 5 wheat / 8 wheat / 10 sheep, the south road left a choice one road farther on between a 3:1 port on 8 wheat and the sheep port on 10 sheep. Both sites and their connecting edges were available after the eighth setup road. The existing road policy would head inland to two sites. Penarboy settled one at pick 3 and shaun95 settled the other at pick 5. A third road direction offered other alternatives, including a two-hex site. After the opening labels were recorded, inspection of the final board confirmed NoisePond (turquoise) occupied the 2:1 sheep port. NoisePond finished with five points and Penarboy (green, seat three) won with ten. The replay outcome cannot tell us how NoisePond would have finished with the inland road. [Full replay, opening and Game end](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N) · [Public board](https://twosheep.io/puzzle/qAzGFH9z28B30a0)

**Seat four took the two-card grant site first.** shaun95 secured a 3:1 port on 10 sheep / 8 ore, then placed on 11 wood / 5 wheat / 6 sheep. The order gave one wood, one wheat and one sheep, leaving only brick to complete a settlement recipe. Reversing the same sites would have given one sheep and one ore. Both orders were available because seat four acts twice in succession.

## All eight choices

Each rank is one plus the number of legal intersections with a strictly higher score. The pip score weights number tokens by dice probability. The board-share score divides a site's pips of each resource by that resource's board-wide pip total and adds the five fractions. Repeated hits on one hex by different players are possible. These fractions measure access to a resource's tile production. The recipe column ranks the actual site under the project's existing fixed opening planner.

| Pick | Player | Chosen tile faces | Legal sites | Pips | Pip rank | Board-share rank | Recipe rank |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | NoisePond | 5 wheat, 8 wheat, 10 sheep | 54 | 12 | 1 | 12 | 3 |
| 2 | TheSun | 8 ore, 3 brick, 4 wood | 50 | 10 | 4 | 1 | 4 |
| 3 | Penarboy | 6 sheep, 10 sheep, 9 ore | 46 | 12 | 1 | 4 | 2 |
| 4 | shaun95 | 10 sheep, 8 ore | 43 | 8 | 10 | 12 | 4 |
| 5 | shaun95 | 11 wood, 5 wheat, 6 sheep | 40 | 11 | 1 | 7 | 2 |
| 6 | Penarboy | 2 brick, 6 wheat, 4 wood | 37 | 9 | 3 | 5 | 1 |
| 7 | TheSun | 10 sheep, 9 wood, 3 brick | 33 | 9 | 2 | 1 | 2 |
| 8 | NoisePond | 5 sheep, 2 brick, 9 wood | 30 | 9 | 1 | 1 | 2 |

On this draft the recipe planner chose the observed site **1/8** times and ranked it in the top four **8/8** times. The ordinary four-candidate shortlist contained **6/8** observed picks. That shortlist retains distinct alternatives from the raw, pip, recipe and frontier selectors. Top pips matched **4/8** including ties and the top board-share score matched **3/8** including ties. The existing road policy matched **1/8** observed roads. These eight decisions are dependent observations from one board.

The entire board had only four brick pips, from 2, 3 and 12. TheSun picked the unique top board-share site on each turn. Both settlements touch the same 3-brick hex, so an unblocked 3 yields two brick and a robber on that hex stops both. NoisePond's opener touched 9/16 of the board's wheat pips and 3/15 of its sheep pips. Only one of the separately sampled 128 simulator boards had four brick pips or fewer. On the five published U.S. Nationals maps the brick range was 9–11. [Independent board-supply audit](../map-audit/README.md)

## Reproduction

Two independent readings of the public board and action sequence agreed on all 19 hexes, harbor positions, settlement coordinates and road directions. The fixture includes tile IDs and vertex coordinates for each settlement, along with both a compass direction and doubled midpoint coordinates for each road. The four player names follow the replay display. [Fixture](replay.json)

The runner reconstructs the board with the project's standard axial geometry. It checks the tile and number counts, coastal port endpoints, every distance-rule exclusion, and each successive road's legality. It replays the settlement menu with each action scored by the existing recipe comparator and compares the following road with the raw planner on the updated public board. A site's four-candidate shortlist membership can differ from its position on the complete recipe ranking. Fresh replay labels can be appended to the same fixture format for another draft by replacing the board and starting a new ordered pick list.

From this directory, set `repo` to a checkout of `4a066a391add721d5e6c87cb024b479a20c50d5f` with its locked environment, keeping the sibling Brazilian audit helper available.

```sh
PYTHONPATH="$repo/src" PYTHONDONTWRITEBYTECODE=1 "$repo/.venv/bin/python" audit.py
```

The exact-revision run produced result SHA-256 `800ac91378c01f6586e54d4540cc9d55963ec5012bdfcf0eee7605bf7bfc9f28`. The output contains the legal menus, ranks, ties, live recipe and raw choices, opening grant, and expansion options for every observed setup road. [Audit script](audit.py) · [Full results](result.json)
