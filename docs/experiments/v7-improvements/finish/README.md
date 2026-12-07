# Road Building finishes in the production planner

The default `PlannerPolicy()` selects `public-planner-v8`. On a standard four-player board at seven to nine known points, it checks whether an old, playable Road Building card can end the game on this turn. It searches connected empty edges, accounts for remaining road pieces and rival buildings, and recalculates Longest Road after each placement. It can win on the first free road. After rolling, it can also use one affordable road, settlement or city once the free placements resolve. Before rolling, the roads must win on their own.

Immediate winning actions and existing guaranteed build or trade sequences take precedence. When the agent can guarantee a card finish it declines outgoing offers and takes the winning action from the live menu. It recomputes on each free-road prompt, so it can choose a legal winning continuation even if handed a restricted menu. Use `PlannerPolicy(road_building_finish=False)` to run v7.

## Replay regressions

| Untouched simulator board | Released v7 | Production v8 |
| --- | --- | --- |
| 917673001, hybrid field, seat 0 | Won on turn 82 | On turn 78 it proved edges 6 and 7 before rolling. After it played the card and placed edge 6, the fresh menu offered another immediate win on edge 30. It took edge 30 and won. |
| 917673003, three v5 peers, seat 3 | Won on turn 89 | On turn 81 it played Road Building before rolling and won Longest Road with edges 35 and 36. |

Both versions won these games. V8 closed one and two of its own turns earlier. These positions come from simulator play. In a Division 1 tournament replay, a player took Longest Road and then used a Knight for Largest Army on the winning turn. That sequence motivated a search for card-assisted wins. [Human winning turn](https://twosheep.io/replay/-Npjs_p15hAK52Cxs0jv) · [Earlier simulator card study](../../v7-parallel-studies/endgame/summary.json)

The two exact public positions have SHA-256 digests in the [regression fixture](../../../../tests/fixtures/road-building-finishes.json.gz). The [recorded peer-game prefix](peer-history.json.gz) originated in the later `87469a91` regression. The [historical test lane](../../../testing.md#historical-checks) checks both winning turns with the archived evaluator and recorded peer-game prefix.

## Fresh full games

| Opponents | Matched boards | V7 wins | V8 wins |
| --- | ---: | ---: | ---: |
| Heuristic, ore–wheat–sheep and port specialists | 32 | 16 | 16 |
| Three v5 peers | 32 | 7 | 7 |
| Mixed portfolio | 32 | 15 | 15 |
| **All** | **96** | **38** | **38** |

Both agents finished all 192 games, and every paired action-and-offer trace matched. The focal player had zero legal Road Building menus at seven to nine points across these new boards. This sample supplies no direct estimate of how often v8 converts an available card. With zero changed winners in 96 independent boards, a one-sided exact 95% upper bound on the probability of changing the winner under this schedule is 3.07%. [Matched game records](games.jsonl.gz) · [Counts and source checksums](result.json)

## Counterfactual card exposure

On 24 additional boards, the evaluator sampled 216 ordinary late-game positions from all four seats. It granted an old Road Building card from the undealt supply on a native clone. Fifty positions had no copy available and one offered no legal card action. The remaining 165 legal menus included 78 before rolling and 87 after rolling. The evaluator kept the board, hands of resources and known points from each original position. [Frozen sampling design](EXPOSURE-PROTOCOL.md)

Thirteen positions on seven boards had a provable finish. A native clone executed each declared route and won on the same turn in all 13 cases. Four proofs won before rolling, six won after rolling using only the free roads, and three also used a paid build. Several positions came from the same board, and this exercise deliberately supplied the card. [Counts](exposure-summary.json) · [Per-board counts and every executed route](exposure.jsonl.gz)

| Counterfactual position | Actions v8 executed |
| --- | --- |
| Board 932741001, seat 2, seven points | Played Road Building, placed edges 7 and 34, then paid to settle vertex 24 and won. |
| Board 932741003, seat 3, eight points | Placed free edges 38 and 39, then paid for edge 46 and won. |
| Board 932741004, seat 2, nine points | Upgraded vertex 37 immediately. The card could also win after placing two roads, but the city already finished the game. |

## Reproduction

Use the [reproduction guide](../REPRODUCE.md) to prepare a scratch checkout of the original tested candidate. The experiment loads that policy and its card search from the working tree. The v7 policy, simulator driver, public planning dependencies and opponents come from the release checkout. The script checks the control policy against Git commit `8a9f10fb`. Its full-game comparison uses the release's standard once-per-turn proposal schedule. [Frozen protocol](PROTOCOL.md)

```sh
export PYTHONPATH="$V7_RELEASE/src:$V7_RELEASE"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
"$study_python" docs/experiments/v7-improvements/finish/panel.py
"$study_python" docs/experiments/v7-improvements/finish/exposure.py
unset PYTHONPATH
"$study_python" -m pytest -q tests/test_road_building_finish.py
```
