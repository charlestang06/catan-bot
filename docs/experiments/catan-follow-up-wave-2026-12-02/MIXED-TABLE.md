# Turn-win solver against mixed opponents

Both focal policies played all four seats on boards 169120000–169120015
in two lineups. One lineup used three trading heuristics. The other used
one heuristic and the frozen finish and expansion portfolios. The six
clockwise role orders cycled across board and seat assignments, each
appearing 10 or 11 times overall. Both arms faced the exact same role
order for each board, focal seat, and lineup. All 256 games resolved on
the corrected standard simulator with domestic offers disabled.

| Opponents | Planner wins / 64 | Planner plus solver wins / 64 | Mean final known VP, planner / solver | Exact solver changes | Engine-checked proof decisions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three heuristics | 21 | 21 | 6.97 / 6.97 | 15 in 8 games | 42 |
| Heuristic, finish, expansion | 17 | 17 | 6.95 / 6.97 | 18 in 9 games | 30 |

Every matched game retained the same winner. Both solver effects and
their difference were zero. The board bootstrap intervals were [0, 0]
because every observed board difference was zero. An exact one-sided
95% upper bound on the chance of at least one focal win flip on a board
in either lineup is 17.1% under independent board sampling.

Against the mixed lineup, on board 169120001 in seat 3, the planner
would have bought a development card at nine known VP. The solver
exchanged four ore for one wood and built the winning settlement at
vertex 12. Against three heuristics, on board 169120015 in seat 2,
it exchanged four ore for one brick and won with settlement 6
from another purchase decision. Both raw counterparts ultimately won.
Other changes chose different roads, sites, or exchange terms, including
cases where the two policies selected the same action kind.

| Opponents | Mean game p95, planner / solver | Mean game p95 at 8+ VP, planner / solver |
| --- | ---: | ---: |
| Three heuristics | 13.01 / 14.77 ms | 14.68 / 18.63 ms |
| Heuristic, finish, expansion | 12.38 / 13.24 ms | 13.70 / 17.91 ms |

The reported game p95s average within-game percentiles. The 8+ VP column
uses games with at least one focal decision at that score and includes
all focal decision phases. Timings exclude cloned route audits and were
recorded while the other experiments ran on the same machine.

Run `PYTHONPATH=src python -m tools.catan_wave_mixed_study --out NEW_DIR`
in the locked environment. The protocol, 256 game rows, summary, and
source hashes are archived in `runs/follow-up-wave/mixed/`. Regenerating
the summary from the game journal matched the saved summary exactly.
