(four-player-catan-ai-benchmark)=
# How our bot compares with other Catan bots

The [Compact256 search player (V12)](v12.md) won the most games in one shared-table benchmark. Its lead over the [counteroffer bot (V11)](v11.md) remained uncertain after accounting for the three comparisons tested. The benchmark applies to the selected players, rules, and search budgets.

## Common-table results

A **common table** seats one copy of each bot. In this study, every seat order appeared twice across 48 games on 12 boards. All games finished.

| Player | Wins |
| --- | ---: |
| Compact256 search (V12) | 24 |
| Posterior counters (V11) | 15 |
| catanrl-v2 four-player greedy | 5 |
| TSVRN9 v89w | 4 |

[Uncertainty and game records](evidence.md#external-benchmark) · {repo}`Protocol and opponent pins <docs/experiments/catan-and-ai/README.md#common-table-confirmation>`

## What happens when we hold the opponents fixed?

(catanrl-v2-confirmation)=
(tsvrn9-v89w-confirmation)=

A **matched comparison** can instead put one candidate or a baseline in the same seat against three copies of one opponent. V12 won more often than V11 against the pinned catanrl-v2 player. The comparison against the pinned TSVRN9 v89w player was inconclusive. Both used the same board and seat pairings described in the [evaluation guide](method.md#compare-two-policies). [Matched outcomes](evidence.md#external-benchmark)

## What the rules allow each bot to do

(strength-evidence)=

The frozen benchmark let players make multiple offers and collected replies in clockwise order. TSVRN9 v89w can propose offers, reply, and choose a partner. The tested catanrl-v2 and Catanatron policies decline player trades. A later V12 release panel also shared counteroffer terms, bank counts, and the resource types in completed discards. The [adapter guide](adapters.md) explains why the simulator and browser can expose different trade choices. {repo}`Benchmark rules and policy pins <docs/experiments/catan-and-ai/README.md>`

## Local development results

The initial screens and a later mixed release panel each used one board per lineup. They checked that workers could join the same game and handle its decisions. The larger panels above provide the playing-strength evidence. {repo}`Development screens and receipts <docs/experiments/catan-and-ai/README.md>` · {repo}`Mixed release manifest <docs/experiments/catan-and-ai/release-v12-mixed-development.json>` · {repo}`Mixed release outcomes <docs/experiments/catan-and-ai/release-v12-mixed-development-results.json>`

See {ref}`the external opponent studies <external-opponents>` for earlier benchmarks, including tests under other referees and budgets.
