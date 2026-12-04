# Table-aware opening search

The challenger compares V9’s preferred initial settlement with up to three others from its four highest-scoring sites. An alternative must be within five logits of the top settlement. After forcing each candidate, the planner reconstructs the remaining snake draft and scores each legal placement with the pinned V9 opening network. The public board, observed buildings, roads, turn order and grants are sufficient to construct those menus. Projected roads point toward a productive open site two edges away. V9 still chooses the actual road on every setup turn.

After the eight settlements, the planner forecasts all four players on the same 32 hypothetical dice paths. At eight and sixteen rolls it considers holding, buying a city on either original settlement, buying a development card, or paying for a road and a reachable third settlement. Integer exchanges use each seat’s harbors. The frozen V9 economic estimator values the resulting inventories and production. Each candidate receives the focal economic score minus the log-sum-exp of the three rival scores. An alternative must exceed the incumbent by 0.06 on this modeled log-odds scale. Robbers, domestic trade, development-card identity, and multiple future build decisions are outside this economic approximation.

## Public setup diagnostic

The runner played only the sixteen opening actions on twelve new boards per opponent field. From every observed settlement menu it forced the observed pick, then predicted the remaining sequence without seeing the real future placements. It also ran a pip-maximizing rival model with the same projected roads. This tests the placement forecasts when the observed first choice is held fixed. Forecasts starting from overlapping menus on the same board share evidence.

| Field | Exact next site, neural / pip | Exact subsequent sites, neural / pip | Exact return site from a first pick, neural / pip |
| --- | --- | --- | --- |
| Four pinned V9 players | 84 / 18 of 84 | 336 / 47 of 336 | 48 / 6 of 48 |
| Three V9 players and a human-tournament proxy | 70 / 20 of 84 | 227 / 41 of 336 | 31 / 5 of 48 |
| Two V9 players, a heuristic player and a basic greedy player | 52 / 42 of 84 | 142 / 102 of 336 | 19 / 12 of 48 |

With four V9s, the challenger changed 13 of 48 first picks and 3 of 48 second picks. Evaluating the challenger after V9 supplied the incumbent took 41 ms at the median and 590 ms at the 95th percentile. Across mixed tables the challenger changed 7 of 24 focal choices, and across human-proxy tables it changed 5 of 24. The projection assumes every opponent uses the pinned opening network. Its errors increase when the actual lineup departs from that assumption. Each field has its own twelve diagnostic boards. These observations cover neither full games nor outcome calibration of the economic estimator.

For reproduction, run the following from the project root using the project Python environment. CPU and machine load affect latency.

```sh
for field in strong human-style mixed; do
  PYTHONPATH=src PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
    .venv/bin/python docs/experiments/v10-table-draft/diagnose.py --field "$field"
done
```

The per-field results contain the board seeds, counts and latency percentiles. [Four V9s](results.json) · [Human proxy](human-style.json) · [Mixed opponents](mixed.json)
