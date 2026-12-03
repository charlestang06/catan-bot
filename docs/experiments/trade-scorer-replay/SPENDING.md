# Learning which ordinary action a player will take

The fitted model matched **379 of 585 discretionary action kinds** on seven held-out STAC boards. The frozen planner matched **336 of 585**. The paired gain of 7.35 percentage points had a whole-game bootstrap 95% interval of **−0.17 to +13.67 points**. The model captured more of the recorded road purchases and decisions to end the turn. It missed every recorded knight play. Giving each action kind equal weight reverses the accuracy ranking.

| Method | Held-out accuracy | Mean recall across 10 observed kinds | Log loss, nats | Correct on 300 recorded paid builds or card buys |
| --- | ---: | ---: | ---: | ---: |
| Conditional multinomial model | 379/585 (64.8%) | 61.8% | 0.752 | 261 (87.0%) |
| Frozen warmed planner v5 | 336/585 (57.4%) | 79.5% | | 228 (76.0%) |
| Seeded public heuristic | 330/585 (56.4%) | 79.7% | | 233 (77.7%) |
| Development marginal, masked to the menu | 174/585 (29.7%) | 10.0% | 1.085 | 0 |

The paid-action comparison retains every legal kind, including end turn, and groups rows after making all predictions. Its paired gain over v5 was 11.0 points, interval +6.84 to +15.08. Across all 585 decisions the learned model got 127/150 paid roads, 88/174 end-turn decisions and 23/81 bank exchanges. V5 got 99, 42 and 39 respectively. V5 chose the recorded kind on 18/21 knight plays; the learned model chose it on 0/21. The marginal method always selected end turn, the most frequent development label and a legal alternative throughout this panel. The records measure action-kind agreement without evaluating targets or win probability. [Held-out game and class breakdown](spending-holdout.json)

In Season 1 League 2 Game 2, event 57, the actor had two wood, two brick, one sheep, one wheat and three ore. All four seats had two public points. The human built a settlement. The model put 91.8% probability on settlement and the frozen planner picked a road. At event 52 of the same game a different seat had two wood, two sheep, two wheat and two ore. The human and planner ended the turn. The classifier assigned 73.2% to buying a development card. [Exact menus and probabilities](spending-holdout.json)

## Fit and reproduce

The training set contains 440 ordinary decisions across five previously analyzed League 5 games. The physical boards in the seven-game evaluation were held out as complete groups. Each kind receives a single logit regardless of how many target locations or exchange baskets enter the rules engine’s menu. The 21 public features comprise an intercept, own resources, own and leading rival public points, remaining pieces, held development-card count and availability flags. The loss uses an L2 penalty on every class’s coefficient vector. The fit uses only preceding actor-visible observations. Public positions can include earlier private chance outcomes subsequently visible to this actor. Historical actions and the warmed planner’s saved choice appear only as separate training targets or comparison labels. [Frozen specification](spending-protocol.json) · [Parameters](spending-model.json) · [Development results](spending-development.json)

From the repository root with the frozen policy archive extracted as described in the experiment documentation, run:

```sh
experiment=docs/experiments/trade-scorer-replay
export PYTHONPATH="$PWD/runs/second-tournament-replay/policy/src"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python "$experiment/spending_model.py" train --model "$experiment/spending-model.json"
.venv/bin/python "$experiment/spending_model.py" score --split development --out "$experiment/spending-development.json"
.venv/bin/python "$experiment/spending_model.py" score --split holdout --out "$experiment/spending-holdout.json"
```
