# Could a rival already settle the deferred site?

Visible roads identified **one of the two sites a rival eventually claimed**. Only two of the 49 deferred settlements had immediate rival access. Both were reachable at the exact vertex. No rival could already settle an adjacent vertex that would close the site. The acting player eventually secured 42 of the 49 exact sites. [All 49 decisions](results.json)

| Rival access at the card purchase | Decisions | Focal player acquired exact site | Rival acquired exact site | Focal player closed site by settling next door | Still open at game end | Stock losses turned into wins | Stock wins turned into losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exposed | 2 | 1 | 1 | 0 | 0 | 0 | 2 |
| Unexposed | 47 | 41 | 1 | 1 | 4 | 8 | 3 |

On board **998231029**, seat 2 could settle vertex 0 on turn 44. Seat 3 already had a road to that exact vertex and a settlement piece left. When seat 2 bought a card, seat 3 built there on turn 49. Seat 2 won the matched settlement-first game and lost the card-first game. In the other exposed game, the focal player recovered the intended site and still lost a previously won game. Two exposed decisions give little basis for estimating the effect of delaying a purchase, and the second rival claim occurred without immediate access at the time of the initial choice. [Original paired game journal](../games.jsonl.gz)

## Method and reproduction

This post hoc audit includes every changed decision from the frozen 128-board screen. Immediately before the simulator applied the card purchase, the site counted as exposed if at least one rival had a settlement piece left and an existing road ending on a vacant, distance-legal vertex at or directly adjacent to the intended site. The calculation used only public pieces, roads and buildings. A rival could still need resources, could prefer another move, or could extend its road after this observation. Final site and win outcomes come from the original matched journal. [Source and root checks](study.py)

The script checks the frozen sources, journal digest, exact focal action and legal alternative at every root. It reproduces all 49 complete challenger records, including their action and offer trace hashes.

```sh
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-expansion-choice/card-forks/full-games/site-exposure/study.py
```
