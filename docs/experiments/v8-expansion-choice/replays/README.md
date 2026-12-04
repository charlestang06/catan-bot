# What people bought between a road and a settlement

**117 of 409 championship player-games included a city or a development card between the player's first post-setup road and their next settlement.** Those sequences occurred on 75 distinct boards. A player-game counts one seat on one board. The same person may appear in multiple games. [Archive of all 105 games](../../tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz) · [Recount](summary.json)

## Champs Season 35 Division 1

Of 420 player-games, 419 contained a post-setup road. After that first road, the next recorded build or card purchase was a settlement in 245, a development card in 73, another road in 64 and a city in 36. One player made no further build or card purchase. A later settlement appeared in 409 of the 419. Road placements include free roads from a development card. Each player-game enters the analysis once. [Public event schema and coverage](../../tournament-replays-2026-12-02/RESULT.md)

In the game ending **WSgU**, eventual winner seat 3 upgraded both starting settlements, then built a road and a settlement, at zero-based public events 60, 80, 108 and 153. In **kQu9**, eventual winner seat 2 instead led with a road, settlement and two development cards at events 55, 101, 121 and 146. The public post-setup event rows identify the actor and purchase type. They supply **zero verified menus** for counting affordable competing purchases and do not identify the post-setup settlement vertex. [WSgU replay](https://twosheep.io/replay/-Nrm7BoVvcNpjphoWSgU) · [kQu9 replay](https://twosheep.io/replay/-NqZljzUaXdlPB6EkQu9)

## STAC human research league

The twelve league boards contain 2,677 labeled ordinary decisions. We checked each label against the reconstructed acting player's legal menu. The league therefore supplies **zero directly mutually exclusive city-or-settlement decisions** under this definition. [Source and game-level split](../../../../datasets/stac-decisions-v1/README.md) · [Counts by split](summary.json)

For each paid human road we recomputed the vacant, spacing-legal vertices reachable from the player's network before and after adding that exact edge. Exactly one site became reachable after **138 of 239** roads. The records supply no private plan label, and some game prefixes end before the terminal turn. [Geometry](../../../../src/colonist_rl/settlement_sites.py) · [Split results](summary.json)

One held-out sequence shows why order matters. In **s2-league3-game1**, native seat 3 used road edge 66 on table turn 33 (decision 116). With fresh policy memory on each recorded observation, released v8 recommends city 32, city 32 and settlement 50 respectively. Only the human's continuation was recorded. The native snapshots use source-resolved earlier events beyond the archive's strict public prefix. [Recorded legal choices and actions](summary.json) · [Observation construction](../../../../datasets/stac-decisions-v1/README.md)

For planning, retain a reachable site through an intervening purchase when the two builds can be funded in sequence. Test the value of the competing purchase where it actually consumes the site's budget. The replay supplies the timing and available options. Paired games can test whether choosing differently improves wins. [Full-game test design](../PROTOCOL.md) · [Settlement versus card continuations](../card-forks/PROTOCOL.md)

From the repository root, reproduce the recount with `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-expansion-choice/replays/audit.py`. The [STAC corpus](https://aclanthology.org/L16-1432/) provides the research league data under the [original terms](../../../../datasets/stac-decisions-v1/STAC-LICENSE.txt).
