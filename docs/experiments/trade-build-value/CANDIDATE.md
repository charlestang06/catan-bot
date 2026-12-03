# Ranking an offer by the build it could fund

On the five previously exposed STAC development games, the forecast-aware scorer changed 23 of 102 fallback recommendations from the frozen learned scorer. Four of the 102 choices depended on adding the tournament history features to the terms-only forecast. Six differed from using the development class frequencies. Every scorer had the same set of safe offers, and every ranking preserved the learned preference between recipients at identical resource terms. There were 329 first proposal windows and 54 protected incumbent offers. These development counts measure the ranker's output before the final same-turn win veto. [Development counts and changed decisions](candidate-development.json)

## Score

Start with the frozen conditional logit for each safe offer. The set includes offers only when the existing expansion gate, legal bank alternative, public recipient affordability and immediate building-win check admit them. An existing v5 protected offer takes priority. An offer blocked by the protected scorer's route proof stays blocked. The inherited final guard checks the actor's cached proof, immediate winning action and searched winning route. Once the policies reach a different state their offer opportunities can diverge. [Original price and partner ranker](../trade-scorer-replay/learned_trade.py) · [Safe menu](../trade-scorer-replay/price-ablation/ranking.py)

For each distinct price, project a completed exchange from the acting player's known cards. The five tournament classes are road, settlement, city, development purchase and no further build. For each class, calculate its affordable public build value with the cards after exchange and subtract the value of the same class with the original cards. An unavailable build receives the value of the retained hand. The no-build class always receives this retained-hand value. Weight these five differences by the predicted class probabilities. This credits an enabled build, charges a lost build and values what remains in the actor's hand even after a purchase.

The final addition to the offer's learned logit equals this expected difference times 1.861719220058, the frozen learned coefficient for enabling a point build. The class-prior, terms-only and full arms share this conversion and the entire value calculation. The unmodified learned control adds zero. All recipients at a price receive the same addition. The proposal does not forecast recipient acceptance. Rankings describe hypothetical completed deals; paired full games resolve the actual recipient decision and keep refusals and abstentions in the win denominator. The weighted difference is a decision heuristic. The tournament labels contain no counterfactual no-trade outcome. [Implementation](candidate.py) · [Frozen logit weights](../trade-scorer-replay/learned-choice.json) · [Frozen championship model](../trade-scorer-replay/tournament-spending/parameters.json)

## Value of a class

The unit is approximately one building point. The actor must be able to pay the entire recipe, have an available piece or provable card stock, and have the required geometry.

- A settlement or city gains one point. Its best available legal site adds production using the frozen planner's production-to-point ratio of 20/100. Pips are weighted by resource and divided by 36. An improved port rate at a new settlement adds the existing destination planner's expected exchange-rate improvement. A settlement that would take longest road can instead receive its guaranteed point gain.
- A road can make an as-yet-unconnected settlement site immediately reachable. Credit half the site's value above the best already reachable site, multiplied by the fraction of the four settlement cards remaining **after paying for the road**. A road can alternatively earn the two-point longest-road award. The score takes the larger opportunity and gives no expansion credit for an empty destination.
- A development purchase receives the initial deck's victory-card fraction. Before holding largest army, add the starting knight fraction times two divided by the number of additional played knights needed to qualify and surpass the highest rival. This is an approximate development value. Future action-card utility, defensive knights and the exact unseen deck composition are unmodeled.
- Retaining a hand earns 0.15 times best weighted readiness for a physically available point recipe, plus 0.04 per card. Both coefficients come from the protected v5 price rule. City and settlement readiness use its 1.3 and 1.2 weights. When all direct settlement sites are unavailable, a reachable new expansion instead requires the combined road and settlement recipe. The residual term uses the current board's goal set for every projection and charges the full paid build cost.

The class probabilities remain on the original five-class scale. For instance, the championship model can anticipate a same-turn build after another exchange. Here predictions assigned to a currently unaffordable class receive only the hand reserve. The value approximation and the half-credit for a road are frozen design choices. There was no coefficient search. The policy ranks an offer and lets the ordinary planner choose the actual build and target.

In Season 2 League 5 game 1, action 25, seat one held wood, two sheep and wheat. Both scorers offered sheep to seat two. The learned scorer requested brick, while the full forecast requested ore to fund a development purchase and retain wood. A different development decision, game 2 action 146, isolates the history features. Seat four held three brick, wheat and ore. The history-backed scorer offered ore for wood to fund a road; terms-only instead paid brick for sheep to fund a development purchase. [Hands, offered prices and score components](candidate-development.json)

## Reproduce the development check

Extract the frozen v5 package as in the [parent experiment](../trade-scorer-replay/REPRODUCE.md), then run from the repository root with the same locked Python environment.

```sh
study=docs/experiments/trade-build-value
export PYTHONPATH="$PWD/runs/second-tournament-replay/policy/src:$PWD/$study"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
.venv/bin/python "$study/test_candidate.py"
.venv/bin/python "$study/development.py"
```
