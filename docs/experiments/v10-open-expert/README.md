# Opening pair value from terminal wins

This opening challenger estimates how an ordered pair of starting settlements relates to winning. Its eleven coefficients use production, resource scarcity, building-recipe rates, early access to cities and settlements, ports, roll coverage, and the second-site wood grant. The first and second picks each consider the entire legal menu. Twenty deterministic snake-draft scenarios from the existing V9 draft model supply possible intervening picks. The final comparison includes competitors' pair values. V9 retains all actual roads, trading, spending, and robber decisions.

The fit uses archived simulator results. Historical V8/V9 opponents, rules and markets differ from the production V10 research panels. The historical features and coefficients are training data. All playing-strength comparisons for the new policy belong in the shared production runner.

## Training data and split

The [V8 opener archive](../v8-ssl-scale/README.md) supplies 3,840 observed second settlements and eventual outcomes. The [directed V9 study](../v9-planner-release/README.md) supplies observed initial pairs across seven opponent fields. Its repeated placements on the same board, field and seat are collapsed to their mean win target. A second loss compares alternative opening pairs on the same historical board, focal seat and chance seed in the [repaired opening studies](../hexn-reproduction/OPENING-REPAIR.md) and the [fifth-candidate experiment](../fifth-opening-candidate/RESULT.md). The latter experiments shared the post-opening policy across alternatives. Changing an opening can also change opponents' intervening picks.

Board IDs are split by SHA-256 before fitting. An ID hashing to zero modulo five is held out, and all seats and alternative outcomes on that board use the same split. The fit contains 2,200 distinct training boards. There are 510 different audit boards. The play-time function receives only the mover’s public board and legal actions. Coefficients are frozen constants and the fit needs no runtime dependencies beyond those used by the planner.

The linear fit gives equal weight to the group-centered observed-outcome loss and the paired outcome-difference loss. In the first loss each historical source/opponent field is centered separately. In the second each matched assignment receives total weight one irrespective of its number of distinct opening pairs. The ridge penalty is 0.06 after feature scaling. Early purchase features use 96 shared dice sequences and the same archived opening schema. The fit checks recovered production against each archived HexN arm that records the actual resource-pip vector.

## Held-out diagnostic

On 838 held-out observed examples, the group-centered squared error was **0.182735**, versus **0.186057** when using only the group's mean outcome. This is a measure of within-group association with the winner. Both observed and predicted values are centered within the audit group for this descriptive comparison. Among pairs where choosing a different opening changed the focal winner, the fitted score favored the winning opening **12 of 28** times on held-out layouts, versus 65 correct, 31 incorrect and two ties in the training data. The paired validation is weak. A fresh production win comparison is needed to decide if it improves the current player. [Frozen coefficients and split statistics](fit.json)

Reproduce the fit from this checkout with the project Python environment.

```sh
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python docs/experiments/v10-open-expert/fit.py
```
