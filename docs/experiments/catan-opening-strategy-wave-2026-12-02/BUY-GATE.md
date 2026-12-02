# Public point paths before a development purchase

The BUY gate gained two wins against three heuristics and lost three
against mixed opponents. Both board intervals crossed zero, and the gate
lowered mean focal VP in both panels. It recovered a settlement under
immediate rival pressure, while some passes surrendered gains from Knights
or exposed larger hands to discards. Keep raw as the default and park this
gate.

## Frozen rule

The experiment gave the raw planner one chance per turn to substitute an
exact bank exchange or END for a planned development-card purchase. The gate
requires a city upgrade or connected settlement recipe supported by the
public board and remaining pieces. The bank nominee must strictly improve the
closest eligible recipe deficit. The earlier eight-path probe then compares
that exchange, END, and the original BUY on the same four-roll paths. It
holds the board and robber fixed, checks direct builds and builds after one
further bank exchange, and credits BUY with the standard starting VP-card
fraction. The root scorer uses the focal observation, exact menu, public
bank lower bounds for same-turn projections, and the focal hand.

A substitute must score at least .50 and lead BUY by at least .125, one of
the eight paths. The highest qualified score wins, with END first on an
exact tie. The gate preserves the purchase while own known VP is below five
and rival public VP is below seven, and from nine own known VP where a VP
card can clinch immediately. At eight or more rival public VP, the exchange
must leave a build funded now. A public win proof or exhausted proof budget
preserves raw. After an override, raw chooses the remaining actions that
turn, including any later BUY.

The previous effects TRAIN split contained 33 selected raw BUY disagreements.
The exact frozen gate matched ten of those roots across eight boards, six
END and four bank exchanges. Among those selected TRAIN roots, the alternate
roots' board-weighted paired differences versus BUY were +.2891 in utility
and +.3281 in probability of an actual point by the end of the next own turn.
These are conditional calibration estimates. The fixed gate and runner
were committed at `47eba308` before any fresh evaluation. On excluded smoke
board 7, all eight games resolved and the gate made 11 exact overrides.

## Matched full games

The corrected standard simulator played all four focal seats with domestic
offers disabled. The three-heuristic panel used boards 169160000–169160015.
The mixed panel used disjoint boards 169160100–169160111, facing fixed
heuristic, finish and expansion opponents with the six clockwise role
orders cycled across assignments. Arms shared the exact board, seat and
opponent roles in each pair. Board bootstrap intervals resample whole
boards. Timing measures policy selection, with game p95s averaged across
games. Other experiments ran concurrently.

All 224 games resolved. The win and score contrasts below are gate minus
raw. The game p95 columns show raw and gate timing, averaged across games.

| Table | Wins raw / gate | Gains / losses | Win difference, 95% board interval | Final VP raw / gate | VP difference, 95% board interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three heuristics | 14 / 64 · 16 / 64 | 7 / 5 | +3.13 pp [−6.25, +14.06] | 6.875 / 6.828 | −.047 [−.313, +.219] |
| Mixed | 13 / 48 · 10 / 48 | 1 / 4 | −6.25 pp [−16.67, +4.17] | 7.083 / 6.896 | −.188 [−.500, +.042] |

| Table | Game p95 raw / gate | BUY-intent p95 raw / gate | Executed buys raw / gate | Mean last turn raw / gate |
| --- | ---: | ---: | ---: | ---: |
| Three heuristics | 17.63 / 15.89 ms | 3.21 / 5.66 ms | 295 / 257 | 97.56 / 99.16 |
| Mixed | 15.19 / 14.78 ms | 3.48 / 4.30 ms | 211 / 178 | 98.98 / 97.52 |

The gate changed 93 decisions across 32 games and 16 heuristic boards
(74 END, 19 trades) and 60 decisions across 20 games and 11 mixed boards
(50 END, 10 trades). At rival eight or higher, it changed five heuristic
and three mixed decisions, all to exchanges that immediately funded a
point build. It made 11 changes from below five own VP, all passes at rival
seven.

For each changed game, the run saved the first exact divergence on the
common trajectory. The table follows focal VP from that root through the
current, next and third subsequent own turn, carrying a terminal score
forward when the game ended sooner. These averages are over changed game
pairs. Later overrides and chance interactions can contribute to the paths.

| Table | Changed pairs | Current own turn VP difference | Next own turn VP difference | Third own turn VP difference |
| --- | ---: | ---: | ---: | ---: |
| Three heuristics | 32 | −.094 | −.344 | −.438 |
| Mixed | 20 | −.350 | −.250 | −.200 |

Within these changed pairs, 34 of the corresponding raw first purchases
drew Knights and ten drew VP cards. The two lineups used different boards.
The changes in win rate describe each matched panel. The difference
between lineups combines changes in opponent policy and sampled boards.

## Exact first changes

- On heuristic board 169160005 in seat 0, the first change came at eight
  own known VP against a rival at nine. The gate traded three ore for
  wood, then its continuation built settlement 37 to reach nine. The raw arm
  bought a Knight, ended the turn at eight, and lost before its next turn.
  On its next turn the gate arm won by buying a VP card. This was the only
  gate change in that game.
- On heuristic board 169160007 in seat 1, the gate passed at six VP, retained
  its resources, then discarded four cards on a seven before its next turn.
  The raw arm bought a Knight, played a Knight for Largest Army on the next
  own turn, and led 8–6 at that horizon. Raw won and the gate arm lost with
  seven. The eight-path estimate treats a seven as zero production. The
  hand loss and the two-point Knight route explain why these trajectories
  differed from the estimated short build path.
- On heuristic board 169160000 in seat 0, passing instead of BUY preserved
  resources without changing the current or next own turn score. The gate
  arm bought a Knight on its next turn, led 6–5 by the third own turn, and
  won after the raw arm lost with nine. This was the only gate change in
  the game. The payoff appeared after the original probe's label horizon.
- On mixed board 169160106 in seat 3, the gate passed at six VP and built
  settlement 27 on its next turn. It led 7–6 by that turn and 8–7 by the
  third own turn. Raw reached ten first while the gate finished on nine.
  The gate made three more purchase changes after that first pass.

## Reproduction

Use the locked Python environment and the earlier effects TRAIN packets.
The ignored `runs/opening-strategy-wave/buy/` archive contains the exact
gate and source bindings, 112 matched-pair packets, exact actions and draw
records, and results. A verification pass checked each packet digest,
reconstructed the summaries, reproduced all 153 exact overrides from
their saved public menus, and checked the calibration and source digests.
The focused simulator, topology, forecast, and policy suite passed 105 tests.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.buy_point_gate_study --workers 2 --out NEW_DIR
```
