# Pricing purchases after the championship brick-port opening

**The pricer preserved the brick-port plan.** Vertex 33 was the exact site competing with a card in 12 of the harbor-road futures and one inland-road future. The pricer chose to settle in all 13 decisions. These cover 12 distinct chance sequences because one sequence reached this choice after either road. The pricer deferred three other sites across the 96 road-and-tape combinations. Those moves changed no focal wins or port acquisitions. [Prices, card faces and complete game records](games.jsonl.gz)

| First road | Focal wins, stock / priced | Acquired the brick port, stock / priced | Used its 2:1 exchange, stock / priced |
| --- | ---: | ---: | ---: |
| Recorded road toward the port | 19 / 19 | 38 / 38 | 27 / 27 |
| Inland alternative | 23 / 23 | 6 / 6 | 4 / 4 |

Each count has a denominator of 48. The two approaches to the board shared the same future tapes. Changing the opening road had a much larger effect on which port the player could reach than changing the purchase rule. [Outcomes by road and policy](summary.json)

On tape 38, the harbor opening reached a turn-14 decision at vertex 33 with one wood, one brick, two sheep, one wheat and one ore. The pricer valued settling at 1.087 projected points versus 0.641 for the blind card. It estimated a 76.6% chance of recovering the site by the second own turn and an expected 0.22 brick lost while waiting. On tape 41 it deferred vertex 5, projecting 1.411 points for the card and 1.365 for settling. It drew a Knight. The focal player finished with six points after buying and seven after settling, and a different opponent won. [Exact observed views and realized continuations](games.jsonl.gz)

You can inspect the [turn-14 player observation](vertex-33.json) directly with the released pricer.

```sh
uv run colonist-rl price-wait --observation docs/experiments/waiting-cost-pricer/extended/championship/vertex-33.json --site 33
```

We reconstructed the eight recorded settlements and roads from Season 35 Division 1 game `-NplKRxD_JeajiKo7I-h`. The two positions differ only in the first road, the observed harbor road (viewer edge 66, native edge 41) or the inland alternative (viewer edge 58, native edge 13). The brick port is native vertex 33. The actual first post-draft human purchase was a development card before any settlement was legal. Later the player secured the port and used two-brick exchanges to buy more development cards. [Reconstruction and original event sequence](../../../v8-conditional-settlement/brick-port/README.md)

For each road we replayed the same 48 new chance sequences once with stock v8 at the focal seat and once with the waiting-cost pricer. The other three seats use stock v8 and the policies start with fresh memory after the forced draft. The observer records the first qualifying public view and price. For actual card substitutions it records the realized draw after the purchase. The scorer checks the common deck and dice and confirms that the first different action is the recorded intervention. Games without a substitution must have identical action traces and terminal records. The replay also checks both stock controls against the older tape zero on the same layout. Interpret these as 48 possible futures of one historical draft in the simulator. [Registration](../PROTOCOL.md) · [Study code](study.py)

From the repository root, run the following commands to reproduce the scores and representative games.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
script=docs/experiments/waiting-cost-pricer/extended/championship/study.py
.venv/bin/python "$script" score
.venv/bin/python "$script" replay
```
