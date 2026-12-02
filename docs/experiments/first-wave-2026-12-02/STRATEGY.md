# Opening strategy portfolios

The fixed finish portfolio won 16 of 48 matched games, five more than the raw
planner. The stronger opening-geometry rule added two wins over a fixed
portfolio selected in the same training folds. The experiment required four.
The terminal-win tuning and fresh comparison stayed closed.

## Design and panel

All arms used the same raw planner during setup. Each fixed portfolio then
ranked the current legal actions with different build, maritime exchange,
and award priorities.

- **Production** favors city production and the wheat and ore that fund it.
- **Expansion** favors settlements, roads that advance toward productive
  sites, and ports that improve current maritime rates.
- **Finish** buys development cards more aggressively, plays Knights ahead
  of the normal economy, and prioritizes roads that approach Longest Road.

The selector records two features on the focal player's first own turn. The
first measures expected wheat and ore production relative to wood and brick.
The second measures the best connected settlement site or site unlocked by one
road, using production pips and port access. Each feature can select a fixed
portfolio for the rest of the game. Decisions still use the live player view.
The runner verified identical opening features across arms for every board and
seat.

The corrected simulator completed 192 games across all four seats of boards
`169020000`–`169020011`. All arms used the same three persistent heuristic
opponents, standard 10-VP rules and legal maritime trades. Every game recorded
zero domestic offers and zero trade responses.

An independent corrected-engine replay reproduced winner, final VP and step
count for all 144 portfolio games. It checked 12,270 focal decisions for
exact menu membership, including 5,168 forced actions. The replay stepped
3,493 city, settlement, road and Knight actions in copied near-win states.
It found 69 immediate winning actions across 31 decisions. The portfolio
selected a winning action in all 31.

| Arm | Wins / 48 | Mean final VP | Win-rate difference vs raw | Paired board bootstrap |
| --- | ---: | ---: | ---: | ---: |
| Raw | 11 | 6.83 | | |
| Production | 12 | 6.58 | +2.08 pp | −10.42 to +14.58 pp |
| Expansion | 15 | 7.06 | +8.33 pp | −2.08 to +18.75 pp |
| Finish | 16 | 7.31 | +10.42 pp | 0.00 to +20.83 pp |

The intervals resample complete four-seat boards. The finish arm bought 316
development cards and played 166 Knights, compared with 228 and 115 for raw.
Expansion built 92 settlements after setup and traded with the bank 418 times,
compared with 73 settlements and 291 trades for raw.

## Opening geometry screen

For each held-out board, the rule chose the training winner among the three
portfolios separately on either side of a prespecified zero threshold. The
comparator chose one fixed portfolio from the same 11 training boards. Ties
used fixed portfolio order. To qualify, a feature needed different winning
portfolios in its two groups, at least 12 cases per group, at least four extra
held-out wins, and positive wins on at least three distinct boards.

| Opening feature | Cases below / at or above zero | Rule wins | Cross-fit fixed wins | Difference |
| --- | ---: | ---: | ---: | ---: |
| Production balance | 18 / 30 | 9 | 12 | −3 |
| Expansion access | 31 / 17 | 14 | 12 | +2 |

Expansion access improved outcomes on three boards and lost ground on one.
In the full exploration panel, finish led below the access threshold (11/31)
and expansion led at or above it (6/17). A selector with the eventual winner
of every game available would have chosen a successful portfolio in 24/48
cases. This counts heterogeneity in terminal outcomes, including chance.
The held-out rules measure how much of that variation the starting features
can use.

The runner supports four paired antithetic terminal-win updates on separate
training boards `169020020`–`169020035` and a frozen selector evaluation against
raw and the best fixed portfolio on `169020100`–`169020111`. Both splits remain
unopened.

## Scope and reproduction

The portfolio ranks approximate some longer-term plans. The early Longest Road
screen can miss a bridge joining two existing road components. This affects
non-winning road priorities. The immediate-win override uses the corrected
public award and build rules. The development deck estimate uses recent public
draw events and can overestimate the available stock. Actual purchases always
come from the current legal menu.

Run with `PYTHONPATH=src` and the pinned project Python.

```sh
python -m tools.strategy_controller_study --workers 2 --out runs/first-wave/strategy
```

The local run directory contains the source-bound intent, 12 complete
board journals, exploration summary, and replay audit. The bootstrap
intervals and screen are descriptive for this small training panel.
