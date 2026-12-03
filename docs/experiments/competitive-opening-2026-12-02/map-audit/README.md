# How typical were the five 2021 U.S. Nationals boards?

All five published boards had **12–14 wheat pips and 9–12 ore pips**. Of 128 fresh simulator boards, **38 (29.7%)** fell inside both ranges. The map sheets cover three preliminary rounds, the semifinal and the final in Minneapolis. They show terrain and dice tokens. Player placements would require a separate source. [Official map sheets, pages 1–5](https://www.catanstudio.com/wp-content/uploads/2022/08/Maps_USA_2021.pdf)

| Round or sample | Wood | Brick | Sheep | Wheat | Ore |
|---|---:|---:|---:|---:|---:|
| Preliminary 1 | 12 | 11 | 10 | 13 | 12 |
| Preliminary 2 | 13 | 10 | 11 | 14 | 10 |
| Preliminary 3 | 12 | 9 | 14 | 12 | 11 |
| Semifinals | 14 | 10 | 12 | 12 | 10 |
| Finals | 12 | 10 | 15 | 12 | 9 |
| Official mean, 5 boards | 12.60 | 10.00 | 12.40 | 12.60 | 10.40 |
| Simulator mean, 128 boards | 13.05 | 9.47 | 13.02 | 12.92 | 9.54 |
| Simulator range, 128 boards | 7–19 | 4–15 | 7–19 | 7–18 | 5–15 |

The official wheat totals clustered around the simulator mean. The simulator included 35 boards with wheat below the official range and 37 above it. Ore was below the official range on 38 boards and above it on nine.

Comparing samples of equal size, **1.06%** of five-board subsets drawn without replacement from the 128 simulator boards were at least as tightly grouped in both wheat and ore as the five tournament layouts. The exact count was 2,800,814 of 264,566,400 subsets. This comparison allows the ranges to start anywhere and requires spans of at most two wheat pips and three ore pips. It describes one tournament and one simulator panel. Additional events would show whether the pattern repeats.

For opening experiments, score the fresh simulator sample as a whole and also report a prespecified panel with similar wheat and ore supplies to these layouts. A separate scarcity panel can answer whether a policy benefits from extreme resource shortages. Tile totals measure whole-board supply. Evaluating competition for a high-yield intersection also requires its position and the legal sites remaining at that pick.

## Method and reproduction

The transcription groups all 90 productive hexes by event round and resource. Each of the 19-hex layouts included a desert. All five token multisets and terrain counts passed the standard-board check. A token contributes its number of two-dice combinations, from one pip for 2 or 12 through five for 6 or 8. Each board sums to 58 pips. One pip corresponds to one production trigger per 36 rolls in expectation on a single hex before robber effects. [Transcription](official-layouts.json)

The simulator sample used wrapper seeds 198762000 through 198762127 inclusive. The runner reads only the initial player's public `board.tiles`. It used the published planner revision `4a066a391add721d5e6c87cb024b479a20c50d5f` and Catanatron `ecf931181b9a65bb4116a2153fb78c16f1438e00` with official spiral number placement and the wrapper's +1 backend seed offset. An exact-revision rerun reproduced the output SHA-256 `9c1d9c1dc999f13cc4d7f16808052110ab757bbf514e721c2198b7ead76c06bd`. The equal-size subset counter also matched brute-force enumeration for nine checks on the first 15 boards. [Runner](audit.py) · [Per-board results and counts](result.json)

Run from the audit directory with `repo` set to a checkout of that planner revision containing the locked environment.

```sh
PYTHONPATH="$repo/src" PYTHONDONTWRITEBYTECODE=1 "$repo/.venv/bin/python" audit.py
```
