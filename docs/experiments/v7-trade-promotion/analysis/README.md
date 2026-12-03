# Verify the v7 trading comparison

Each row in the game archive contains three independently played terminal games on the same board, in the same seat, against the same opponents and chance seed. All four seats stay together within every confidence interval. Read the registered [promotion thresholds](../PROTOCOL.md) before interpreting results. The pilot and development panels have separate summaries.

## Statistical estimates

The primary difference is the left player's win indicator minus the right player's win indicator, averaged over seats and then over boards. Twenty thousand percentile-bootstrap draws use seed 199203947. We report ordinary two-sided 95% intervals and a simultaneous 95% family for the three full-panel pairwise contrasts using tail probabilities 0.05/6 and 1−0.05/6. Lineup and seat breakdowns are descriptive. Every assigned game contributes to every full-panel contrast, including identical trajectories. A decision about deployment also uses the separately registered adoption test. [Paired estimator](paired.py)

The independent verifier derives the seed and lineup for every slot, checks the physically distinct layout assignments, source digests and complete terminal coverage, and recomputes all three full-panel intervals from raw paired winners using per-board discordant win counts. It checks each accepted or declined offer, protected price, sender's hand, final winning points and the paid-build ledger. The simulator checks exact player-visible legality, winning-route protection and conservation as it plays. [Archive verifier](verify.py) · [Gameplay protocol](../games/README.md)

## Destination and purchase measures

Each policy names its first setup-road destination before the focal player can trade. The summaries distinguish a missing target, a target acquired during the second setup placement, and an ordinary paid settlement on that exact vertex. The paired destination difference counts paid arrivals per named assignment and recomputes that denominator in each board bootstrap. A second setup acquisition is common to both arms. The difference is consequently the same if setup acquisitions are counted as successes. Arrival quantiles condition on a paid arrival and use the global turn number. Counts at global turns 20, 40 and 80 help interpret timing alongside coverage.

For each accepted learned fallback, we record the actual first paid purchase on the offer turn. When it is a road, we compare that edge to the first edge of the pre-offer route. Later settlement must use the exact vertex named at proposal time. The delay summaries condition on that vertex being reached. These counts describe accepted trades on each policy's own trajectories. A game can contribute several trades. Terminal win comparisons measure the whole policy on matched assignments.

## Decision replays

At the first different proposal in each matched assignment the two agents must have the same prefix, protected price, setup, target and remembered route. If all submitted proposals coincide, both terminal histories and winners must match. For each contrast the first inspection takes the earliest board and seat where either side's offer was accepted at that divergence. If no changed offer was accepted, it uses the earliest difference. A second inspection illustrates a weak trade using the first divergence where the left-side offer was accepted without a paid build on that turn. Both selections are independent of the final winner.

Each selected case replays both complete games, saving the pre-offer public view, recipient and price, actual replies, focal turn actions and each named recipient's next turn. Eight STAC price features are independently reconstructed from the public view and the acting player's hand. When destination repricing applies, we check the reconstructed base logit, destination ETA and the resulting score. Both full terminal trace digests must match the original records. [Decision inspector](decision_replay.py)

## Reproduce

From the repository root, create the native v7 export and locked environment as in the [gameplay instructions](../games/README.md), then run:

```sh
study=docs/experiments/v7-trade-promotion/analysis
export PYTHONPATH="$PWD/runs/v7-trade-promotion/native/src"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
for panel in smoke development pilot confirmation; do
  .venv/bin/python "$study/paired.py" "$panel"
  .venv/bin/python "$study/verify.py" "$panel"
done
for comparison in learned_minus_default candidate_minus_learned candidate_minus_default; do
  .venv/bin/python "$study/decision_replay.py" confirmation "$comparison"
done
.venv/bin/python "$study/decision_replay.py" confirmation candidate_minus_learned --unconverted
```

To regenerate the confirmation figure, run `Rscript --vanilla plot.R` from this directory. The script uses base R, jq and pdftoppm.
