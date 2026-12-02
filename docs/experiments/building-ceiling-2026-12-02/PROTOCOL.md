# Building-point ceiling and development purchases

The earlier BUY gate had opposite win directions across lineups. The
deterministic completed search skipped the 18 audited purchase roots. This
study forces exact first actions in naturally reached menus, then plays to
a winner. The tested policy and data collection live in this study directory.

## Public ceiling

On the standard board, existing buildings and roads remain in place.
Start reachability from all own building vertices and the unblocked
endpoints of all own roads. Traverse empty and own road edges. Block
rival-occupied edges and rival building vertices, including passage through
those vertices. Filter out occupied sites and neighbors of all existing
buildings. The largest independent set on the remaining reachable sites
bounds the number of additional settlements under the distance rule. The
standard board vertex graph is bipartite, so the independent-set size is
the site count minus maximum matching size.

Add the existing building count, cap total sites at the inventory of
settlement and city pieces, and add at most one upgrade point per site up
to total city inventory. This grants unlimited resources and road pieces,
permits every currently accessible empty edge to remain available, and
ignores future rival obstruction. City upgrades can recycle settlements.
The relaxation yields an upper bound even if the actual attainable score
is lower. An upper bound of ten or more leaves the building race unresolved.

For the decision stratum, add the focal player's known VP cards and two
points per currently held award. A total of nine proves the need for
another non-building source, even granting retention of current awards.
A total below nine gives a stronger bound and is reported separately. A
building action can still change award ownership. The journal records the
building-only bound, hidden points and current awards separately.

## Assignment and interventions

Audit every focal post-roll menu from four own known VP with legal BUY and
END on the original planner trajectory. Separate menus with an immediate
point route from buy/hold menus. Replay the first of each class per board,
seat and ceiling stratum. Use all four focal seats with three heuristics
or the repository's mixed heuristic/finish/expansion lineup, assigned by
board-plus-seat parity. Domestic offers are disabled.

Force BUY, END, or the best-pip direct city or settlement if available.
Otherwise force one exact legal bank exchange and the newly funded point
build, ranked by pips among the helper's city and settlement nominees.
The trade is deterministic and its follow-up is checked against the legal
menu. After the forced sequence, the planner owns the remaining moves,
including any same-turn purchase. END spends the rest of the turn.
An incumbent outside these arms gets its own replay. Terminal wins are
binary and truncated games fail the study.

Use two matched futures per root. The study tape permutes the remaining
development deck once per future and keys rolls to public turn and steals
to turn and occurrence. Arms share initial hidden holdings and the same
remaining-deck permutation. Different action sequences can consume that
permutation differently. Root actions are selected from the focal view
and exact legal actions before any future is initialized. The continuation
actor receives only legal observations, including cards after it draws
them. The panel samples futures conditional on simulator hidden state.

The frozen candidate chooses BUY when the ceiling including known points
is nine and otherwise keeps the incumbent. Compare that choice against
the unchanged planner at its natural roots. The intervention is one-time.
Report paired wins and percentile intervals from 20,000 resamples of
whole eligible boards. Separate lineup estimates use each lineup's own
eligible boards. Menu counts include repeated opportunities in a game and
are exposure counts.

Smoke uses board 169370000. Development uses 169370100–169370107.
The same frozen candidate runs on held-out boards 169370200–169370215.
No fitted weights or production changes.

## Reproduction

The run directory contains a source archive with the base revision,
exact working-tree package and helper sources, engine lockfile and runner.
Extract it into a dedicated directory before running either panel. Use the
repository's locked Python environment from that directory.

```sh
PYTHONPATH=src:. /path/to/locked/python docs/experiments/building-ceiling-2026-12-02/study.py holdout NEW_RUN_DIR --workers 4
```

Replace `holdout` with `development` for the development panel.
`verify.py` reads the generated panel directories and checks assignment
coverage, the public bounds and legal root actions, same-turn sequences,
terminal labels, and the journal digest and aggregate statistics.
