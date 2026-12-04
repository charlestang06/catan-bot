# Trading toward the named settlement

The candidate changes the resource terms or partner of an extra offer when there is a specific nearby settlement to fund. Its starting point is the installed learned planner's actual, finish-checked offer. The candidate inherits v7's ordinary actions. Its protected proposals use the standard price. Repricing runs only on the extra road or development-card offers the installed planner would send. [Locked rule](protocol.json) · [Implementation](policy.py)

The remembered vertex must still be available under the public distance rule and reachable by zero or one further road. The player must have the required pieces. V7's existing late-game boundary limits intervention to earlier positions. The candidate enumerates the installed scorer's menu with its one- and two-card prices, native fallback eligibility and clockwise tie order. It checks the recipient can hold the requested card and applies the installed recipient finish check before dispatching any replacement.

Each price retains the human-trained resource and recipient score. Its adjustment is minus the natural logarithm of one plus the anticipated turns to afford the remaining road and settlement. The estimator reuses the 32 hypothetical dice paths in v7's route valuation and the actor's existing harbor rates. It carries the connecting road's cost together with settlement resources. If a development card is the only newly funded purchase on an unconnected route, it deducts that cost first. On an already-connected route it also charges a newly financed, unrelated road when development is unavailable. When the entire route can already be financed after the deal, it reserves the cards. The future dice are fixed synthetic paths shared across alternatives. The forecast has a 12-own-turn horizon and assumes current nominal production and ports. Opponent interference, new production and the real ordinary planner's decision to save for a city can affect the eventual purchase. No additional score weights were fitted.

On excluded board 199200900, seat three had one wood, one wheat and two ore. Its current target was vertex 50 with one connecting road remaining. These are whole-policy outcomes with subsequent repricing and ordinary decisions. [Public state, prices and terminal traces](development-check.json)

Across the 64 development assignments, the first extra price changed in 25 games on 13 boards. On those common views the model projected the candidate's funding time at 2.96 own turns, compared with 3.75 for learned pricing if both prices were accepted. Only four changed positions had both prices accepted. The projected funding difference was substantially larger than the observed difference under actual replies and subsequent decisions. [Development receipts and paired purchases](development-mechanism.json)

From the repository root, extract the frozen native v7 runtime and run the checks. [Runtime setup](../games/README.md)

```sh
export PYTHONPATH="$PWD/runs/v7-trade-promotion/native/src"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python docs/experiments/v7-trade-promotion/candidate/verify.py
.venv/bin/python docs/experiments/v7-trade-promotion/candidate/development_mechanism.py
```

The first comparison follows the frozen smoke board and development assignments in order until a real price changes, replays both policies through the terminal winner, checks the incumbent's base menu and finish checks, and independently enumerates the cost of the alternative holdings. The second uses the completed 16-board development case archive. It reconstructs the first shared divergent view of every changed assignment, recalculates both funding estimates from scalar legal resource accounting on the synthetic paths, and matches the forecast to the exact vertex actually settled under each policy. It is a descriptive mechanism check on development data. [Development comparison](development-mechanism.json) · [Full-game evaluation protocol](../PROTOCOL.md)
