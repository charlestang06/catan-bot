# Choosing a strategy after initial placement

The opening selector won **15 of 48** fresh games. Raw, the fixed
continuation chosen in training, won **14 of 48**. Raw with the
specialists' immediate-win guard won **15 of 48**. The selector's opening
forecasts also had higher error than the training win rates alone.

## Policies

All arms use the raw planner for the two initial settlements and roads.
The selector sees the exact completed snake setup before the first roll.
It assigns one continuation for the game. The continuation replans from the
current player view and returns an action from that view's legal menu.

- **Raw** uses the frozen public turn planner throughout.
- **Expansion** reuses the existing expansion portfolio, which values
  settlement production, port access, and roads toward new sites.
- **Longest Road** ranks the actual edge-simple trail after each connected
  road and after its best connectable second road. The search can join
  separate chains and stops at rival buildings. It respects road stock
  and accounts for the leading rival's public trail and near-term defense.
  The same geometry sorts free roads. Settlements and cities still
  contribute production and points.
- **Knight/city** buys development cards while pursuing the public Largest
  Army threshold and counts Knights in its own hand toward that threshold.
  It plays eligible Knights to advance the race or unblock its production. It prioritizes city upgrades, can trade directly into a city,
  and can save scarce wheat and ore when within one card of that upgrade.

The specialists give priority to an immediate winning build or Knight
identified by the existing public race rules. Forced actions are executed
directly, and prompts outside the specialists' decision rules delegate
to raw. The road search considers two immediately connectable road
placements and holds rival buildings and roads fixed in those projections.

## Fit and evaluation

The selector fits one linear win forecast per arm with standardized
opening features, an unpenalized intercept, and an L2 penalty of 32.
Thirteen features measure building production and recipe bottlenecks,
same-roll wood/brick and development-resource production, current
ports, settlement access, two-road trail room, and the strongest rival
production and trail prospects. The model chooses the arm with the highest
forecast. Every example supplies the terminal win label for all four arms.

Training covers all four focal seats on boards `169170000`–`169170015`.
The highest-win fixed arm is chosen on those 64 cases. Both the model
and comparator are written to disk before starting boards
`169170100`–`169170111`. The fresh panel executes all four fixed arms and
the selector on each of 48 board/seat cases. Each match uses the corrected
simulator, standard 10-VP rules, three persistent heuristic opponents,
legal maritime trades, and domestic offers disabled. Bootstrap intervals
resample four-seat boards.

## Training results

| Fixed continuation | Wins / 64 | Mean final VP | Longest Road observed | Largest Army observed | Dev cards bought | Cities built |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw | 28 | 7.69 | 22 | 25 | 322 | 101 |
| Expansion | 21 | 7.52 | 14 | 21 | 314 | 109 |
| Longest Road | 9 | 6.31 | 52 | 10 | 232 | 58 |
| Knight/city | 22 | 7.55 | 14 | 34 | 412 | 99 |

The road specialist acquired its target award far more often and
built about 43% fewer cities than raw. Knight/city increased
development-card purchases, Knights played (207 vs. 175), and Largest
Army holdings. Raw and Knight/city finished with similar numbers of
city upgrades across the panel.

In leave-one-board-out training, the selector won 24 of 64 compared
with 28 for the fixed continuation chosen in each training fold.
It selected raw 44 times, Knight/city 12 times and expansion 8 times.
Raw qualified as the fixed comparator for the fresh evaluation.

## Fresh results

| Continuation | Wins / 48 | Mean final VP | Difference vs. raw | 95% paired board interval |
| --- | ---: | ---: | ---: | ---: |
| Raw | 14 | 7.29 | | |
| Expansion | 11 | 7.27 | −6.25 pp | −22.92 to +8.33 pp |
| Longest Road | 10 | 6.27 | −8.33 pp | −22.92 to +4.17 pp |
| Knight/city | 17 | 7.42 | +6.25 pp | −16.67 to +29.17 pp |
| Selector | 15 | 7.31 | +2.08 pp | −10.42 to +14.58 pp |

The selector chose raw on 32 openings, Knight/city on 11, and expansion
on five. Longest Road drew zero selections. Relative to raw, the five
gains came from
Knight/city. Three Knight/city choices and one expansion choice turned
raw wins into losses. Across the 192 fixed-arm labels, the frozen
forecast's Brier score was 0.208 compared with 0.203 from each arm's
training win rate.

On the same fresh board/seat pairs, raw with the immediate-win guard
tied the selector at 15 wins. Each arm won five games that the other
lost, and the paired interval for the selector's difference was
−10.42 to +10.42 pp. The guard's single improvement over raw was board
`169170109`, seat 3, where the selector had chosen raw. [Immediate-win sensitivity control](PORTFOLIO-GUARD-CONTROL.md)

| Fixed continuation | Longest Road observed | Largest Army observed | Paid road choices / legal opportunities | Dev cards bought | Knights played | Cities built |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Raw | 16 | 13 | 272 / 389 | 238 | 130 | 71 |
| Expansion | 9 | 11 | 186 / 586 | 223 | 116 | 72 |
| Longest Road | 40 | 11 | 341 / 454 | 198 | 98 | 45 |
| Knight/city | 6 | 24 | 146 / 635 | 317 | 175 | 67 |

An award counts when held at a focal observation before or after a focal
action. Paid road opportunities count post-roll decisions with both
a paid road and end turn on the menu, including repeated decisions on
the same turn. The road specialist held Longest Road in all 10 of its
wins. It also built fewer cities and post-setup settlements than the
other continuations. Knight/city held Largest Army in 13 of its 17
wins, and a city upgrade ended nine of its wins. Its total city
upgrades were close to raw's across the fresh panel.

On board `169170108`, seat 1 produced wheat and sheep on the same roll
of eight. The model chose Knight/city.
That continuation played five Knights, held Largest Army, and won
with its third city. Raw ended at five points. On `169170107` in seat 0,
the model also chose Knight/city. It held both awards at different
points, finished with four VP, and built zero cities. Raw won with a
development-card purchase.

## Verification

The scored train and fresh panels resolved 496 games with zero domestic
offers or trade responses. The runner checked original-menu identity on
46,433 focal decisions. Each of the 48 selected games matched the chosen
fixed continuation's full focal-action digest, winner, final VP and step
count. The independent repeat of the first fresh board reproduced all 20
games. An independent fit recovered the frozen coefficients from the
training journals within `1e-12`. The focused suite passed 163 tests, and
Ruff passed lint and format checks.

## Reproduce

Use the locked Python environment from the repository root.

```sh
PYTHONPATH=src python -m tools.opening_portfolio_study \
  --workers 2 --out runs/opening-strategy-wave/portfolios
```

The experiment directory records the code and backend identifiers, feature
order, board sets, per-game opening and outcome labels, model coefficients,
matched summaries, action-trace digests, and the replay audit.
