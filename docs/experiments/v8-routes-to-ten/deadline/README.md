# Does the player have enough turns to cash its plan?

The chance of losing within six rotations evolves faster than a repetition of the current one-turn threat suggests. On 2,069 end turns in 128 held-out simulations, a rival won before the sixth subsequent own turn in 24.4% of cases. A model trained to forecast that horizon estimated 26.1%. Repeating the current single-rotation probability estimated 12.0%. A position with a quiet next turn can become dangerous after rivals improve their production or get closer to ten. The scores include games the focal player won. [Horizon results and coefficients](forecast.json)

| Horizon in own turns | Observed rival win | Multi-horizon estimate | Repeated one-turn estimate | Brier error, multi-horizon / repeated |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 4.1% | 4.3% | 4.3% | 0.0242 / 0.0242 |
| 3 | 12.2% | 13.0% | 8.6% | 0.0554 / 0.0646 |
| 6 | 24.4% | 26.1% | 12.0% | 0.0989 / 0.1463 |
| 10 | 40.5% | 43.3% | 14.7% | 0.1664 / 0.2884 |
| 14 | 55.2% | 58.5% | 16.7% | 0.2157 / 0.4192 |

Training used the other 384 simulated boards and the previously frozen public features. Only the simulated stock trajectories produced training labels. Windows from the same game overlap. Means of observed and predicted risks count end turns, while Brier scores give each board equal weight. At six turns, the paired board-bootstrap 95% interval for the reduction in Brier error was 0.0297 to 0.0652. Outcomes depend on subsequent choices and the opponents in this simulator panel. [Data and fitting procedure](study.py) · [Protocol](PROTOCOL.md)

In the intervention, the player considers the first alternative that the midgame planner proposes. The planner assigns each route a cost in own-turn units, including a penalty for an insecure award and fixed costs for incomplete routes. The actor looks up the chance of a rival win at both costs, interpolating up to 14 own turns. It accepts a move if it reduces that probability by 7.5 percentage points. Games where the focal player wins early also count as avoiding a rival win. The forecast uses the position before the move, so changes it makes to the board and the rivals' opportunities are approximated only by the difference in route costs. [Independent board and seat assignments](freeze.json)

On **48 fresh boards**, stock, the midgame planner and the deadline rule each won **21**. Five boards presented a different move. The rule accepted two, one per lineup. Full action traces matched the midgame planner on both acceptances and stock on every rejection. Neither accepted move reversed a focal win or loss. On peer board 811290036, the rule chose road 4 over road 17 and changed its estimated rival risk from 24.1% to 11.9%. Both branches won on turn 48. On mixed board 811290041 it chose road 50 over road 3. The same rival won four turns earlier and the focal player finished with three points instead of five. The accuracy gain above applies to forecasts on stock's trajectories. This test found no resulting gain in wins and left the 64-board reserve unopened. [Paired outcomes](screen.json) · [Each decision and route cost](screen-boards.jsonl.gz)

Run `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-routes-to-ten/deadline/study.py check` from the repository root to refit the public forecast and check the recorded policy results.
