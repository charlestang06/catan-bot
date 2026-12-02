# Immediate-win sensitivity control for the portfolio study

On the portfolio study's 12 fresh boards, the raw planner won **14 of 48**
games. Adding the specialists' exact immediate-win check to raw won
**15 of 48**, with one focal gain and zero losses. The paired difference
was **+2.08 percentage points**. The 95% interval from 10,000 board
bootstrap draws was **0.00 to +6.25 points**.

Both arms fully played the same four focal seats per board, seeds
169170100–169170111. They used the corrected standard engine, three
persistent heuristic opponents, raw setup, and no domestic offers.
The treatment called `strategy_controller._immediate_win` at the same
multi-action standard actor-turn decisions as the portfolio specialists.
It used raw whenever that check supplied no immediate win.

The check returned 11 actions, all exact changes from the raw choice on
the same menu. The corrected engine independently validated each as a
terminal win. The guard won all 11 changed turns. Raw won nine of those
turns and eventually won one of the other two games.

- On board 169170109 in seat 3, road 64 won Longest Road at eight VP.
  Raw chose road 12, and seat 0 won five turns later.
- On board 169170105 in seat 0, playing a Knight before rolling won
  Largest Army and the game. Raw rolled first and won on the same turn.

This sensitivity control measures the immediate-win contribution on the
raw continuation. The estimate uses the portfolio evaluation assignments.
The runner and protocol were committed before inspection of the portfolio
holdout outcomes, and the control sits outside selector fitting.

## Reproduction

```sh
PYTHONPATH=src python -m tools.portfolio_guard_control \
  --workers 2 --out runs/opening-strategy-wave/portfolio-guard
PYTHONPATH=src python -m tools.portfolio_guard_control \
  --out runs/opening-strategy-wave/portfolio-guard \
  --verify-archive runs/opening-strategy-wave/portfolios/fresh
```

The run directory contains the source manifest, 12 board journals, the
paired summary, and a verification receipt for all 96 games.

The focused suite passed 66 tests. Ruff lint and format checks passed.
