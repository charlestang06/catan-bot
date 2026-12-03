# Learning which trade a person proposes

On 18 verified directed offers in seven held-out four-player STAC league games, a small model trained on five other league games assigned more probability to the observed offers than either simple reference. It exactly selected the terms and partner twice. Training used 17 of 20 development offers and eight features. Learnable evidence at this scale supports a check on offer ranking. Full-game value is evaluated separately in the paired gameplay study. [Frozen protocol](choice-protocol.json) · [Held-out results](choice-holdout.json)

| Held-out measure | Learned ranker | Price-size prior | Uniform affordable offer |
| --- | ---: | ---: | ---: |
| Exact top choice, fixed tie order | 2/18 | 0/18 | 0/18 |
| Top choice with matching terms | 5/18 | 1/18 | 1/18 |
| Expected top-three coverage with ties shared | 44.4% | 8.3% | 3.8% |
| Mean reciprocal rank within domain | 0.348 | 0.120 | 0.066 |
| Negative log likelihood within domain, nats | 2.745 | 3.667 | 4.345 |

Seventeen held-out offers had prices the model could express. It assigns zero probability to other price shapes, so an out-of-domain offer counts as an exact miss and is excluded from the finite conditional log loss. The improvement in average negative log likelihood over the price-size prior was 0.922 nats. The paired 95% interval from resampling seven whole layouts was 0.655 to 1.282 nats. Tie-adjusted top-one agreement improved by 5.6 percentage points with an interval from −3.0 to +22.2. For the 16 observed proposals made in the deployment window, the learned model had one exact match. Recorded participation and coverage restrict these estimates to people who actually proposed a verified directed offer. [Full denominators, ranks and paired intervals](choice-holdout.json)

In Season 1 League 2 game 2, wire line 1512, the player held one brick, one sheep and one ore. The player offered one brick for wheat to the fourth seat, which could fund a development purchase. Both the conditional model and its deployable version named that exact offer. The incumbent abstained. In Season 2 League M game 3, wire line 2260, the third seat offered wheat for wood to the fourth seat while already holding brick. Both learned versions picked that road-funding offer. The incumbent again abstained. Seat numbers here start at one in snake-draft order. [Decision and label files](../../../datasets/stac-decisions-v1/holdout/)

For each pre-action observation, the model enumerates affordable one- or two-card payments for one different resource and every eligible partner. The conditional likelihood asks how much probability that set gives to the terms and partner the person chose. It never assigns refusal or acceptance labels to other offers. No player names, exact opponent hands, post-action events or eventual winners enter the fit. The eight features describe payment size, newly affordable building types, recipe progress, production, partner card estimates and public points. A fixed zero-centered L2 penalty regularizes the fit. Coefficients are shared across players and resources. Training, dataset IDs, the input fingerprint and coefficients are persisted. In leave-one-game-out development checks, the model reached 3/20 exact matches and 3.049 nats of in-domain log loss. [Fit artifact](learned-choice.json) · [Development checks](choice-development.json)

At deployment, the existing protected proposer keeps precedence. Its trained fallback considers candidates that add an affordable build type and newly enable a geometrically legal road or a development purchase with provable stock. A bank exchange that already unlocks that type removes it from fallback consideration. The model uses the baseline public hand sampler to check that the partner could pay and to veto sampled immediate building-point wins for the rival. Its own immediate, cached and searched win guards remain effective. Incoming responses and all ordinary moves use the incumbent planner. The standalone conditional probabilities govern ranking among prices once proposing. Separate dispatch rules determine whether the game agent sends an offer. [Implementation](learned_trade.py)

To reproduce in the assigned worktree, thaw the previously frozen policy and run from the repository root.

```sh
experiment=docs/experiments/trade-scorer-replay
snapshot=runs/second-tournament-replay/policy
mkdir -p "$snapshot"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$snapshot"
export PYTHONPATH="$PWD/$snapshot/src:$PWD/$experiment"
export PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
.venv/bin/python "$experiment/train_choice.py"
.venv/bin/python "$experiment/evaluate_choice.py" --split development --out "$experiment/choice-development.json"
.venv/bin/python "$experiment/evaluate_choice.py" --split holdout --out "$experiment/choice-holdout.json"
.venv/bin/python "$experiment/test_learned_trade.py"
```
