# Championship opening pairs and the first-city rush

This challenger estimates a player’s chances from the two settlements they will own when the draft ends. It evaluates every legal starting site, projects return picks with the existing twenty-scenario opponent draft, and values the completed pair relative to the rival pairs. V9 chooses live setup roads and all subsequent actions.

The economic forecast uses 24 shared dice sequences covering eight four-roll cycles. Both settlements experience the same die roll. The second settlement supplies the grant. A simulated player buys the first city as soon as the hand and the player’s harbors can fund it, then receives its additional tile production. At four and eight cycles, the forecast counts how many development cards are affordable after that city. A second forecast measures card access for a player saving directly for developments. All maritime trades require whole stacks at the public port ratio. These forecasts assume full production and omit robber moves, discards, player trading and competition for developments.

The nine features cover gross pips, the pair’s share of the board’s wheat and ore, first-city timing, development funding after a city and directly, settlement-recipe supply, port income, a wood–brick return grant, and concentration on a single robber hex. A within-game conditional winner model estimates its coefficients. Strong ridge regularization shrinks standardized coefficients toward a fixed strategy prior. All weights are compiled into the planner. The planner reads public setup observations at decision time.

## Retrospective evaluation

The 105 completed Season 35 Division 1 games have exact terrain, port endpoints, seat identities, ordered eight-site drafts and winners. The fit reuses the archive’s pre-existing 70-game development split and evaluates the coefficients on the other 35. It reconstructs all terrain and ports and checks the faces adjacent to each of the 840 archived placements. Each outcome contributes once per game, with the four candidate seats under the same denominator. Competitors can recur across the two splits. [Game archive](../tournament-replays-2026-12-02/RESULT.md) · [Published split](../trade-scorer-replay/tournament-spending/split.json)

| Winner prediction | Development, 70 games | Evaluation, 35 games |
| --- | --- | --- |
| Fitted ranker | 25 first-ranked winners, log loss 1.358 | 7 first-ranked winners, log loss 1.499 |
| Fixed rush prior | 23 first-ranked winners, log loss 1.440 | 8 first-ranked winners, log loss 1.649 |
| Gross production | 17 first-ranked winners, log loss 1.396 | 9 first-ranked winners, log loss 1.421 |
| Uniform four-seat prediction | log loss 1.386 | log loss 1.386 |

The fitted model performed worse than both gross pips and the uniform prediction on held-out log loss. Coefficients stayed frozen after that result. The archived winner is an observational label and supplies no causal outcome for an unchosen opening. A playing-strength claim requires fresh, paired production games. [Full fit and diagnostics](fit.json)

## Development setup diagnostic

Across eight fresh stock V9 setups, the rush draft disagreed with the recipe policy on 25 of 32 first picks and 20 of 32 return picks. It disagreed with the table-aware policy on 19 first picks and 21 return picks, and with stock V9 on 24 first picks and 21 return picks. All four choices at each menu came from the same public position. Added time after receiving V9’s incumbent was 7.0 ms at the median and 218.6 ms at the 95th percentile. The board’s paired economic scores are computed once and reused on later picks. The game stopped after setup. [Per-choice trace](choices.json)

Reproduce from the project root using the project Python environment.

```sh
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python docs/experiments/v10-rush-draft/fit.py
PYTHONPATH=src PYTHONHASHSEED=917406 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python docs/experiments/v10-rush-draft/compare.py
```
