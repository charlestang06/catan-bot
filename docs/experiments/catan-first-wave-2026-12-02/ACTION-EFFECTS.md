# Paired action effects

The action-conditioned ridge did not clear the advancement gate. On eight
held-out boards it reduced decision regret against passing, but the TRAIN
action-kind averages had lower regret and better ranking. The data support
testing whether an eligible trade or purchase helps the focal player.
They provide little evidence on changes to opponent threats.

## Corrected-engine branches

The capture used 12 TRAIN boards (169030000–169030011) and eight holdout boards
(169030100–169030107), with one focal seat per board, rotated by seed. The
incumbent public turn planner and three trading heuristics played each real
session with domestic offers disabled. On the first post-roll decision of a
focal turn, the study nominated the exact bank exchange that most reduced the
closest reachable settlement or city deficit and included the exact BUY action
whenever legal. An END action and at least one alternative were required.
Capture stopped when both alternative kinds reached three roots or the
session ended. Candidate kinds that reached the quota earlier were still
included at roots selected for the other kind.

Each branch began from a copy of the same corrected game. The engine retained
the realized pre-root hands and deck order. Four shared futures keyed dice
to turn and robber steal randomness to turn and steal occurrence. Legal
follow-ups came from each acting player's current view. Branches ran through
the end of the next focal turn or to a game winner. A focal branch counted as
feasible if it either gained a point or had a legal city or settlement build,
directly or after one exact menu trade. The other per-branch labels were an
actual focal point, any public rival point gain, and a rival win.

Each target was averaged after subtracting END within each paired future.
The four-output ridge fit 11 public features separately for TRADE and BUY,
weighted boards equally within kind, and retained zero differences. Focal
hand, pieces, legal trade identity and production were available as inputs.
Rival information was aggregated as public score and card counts. The fit
used a fixed ridge penalty of five and wrote model weights before opening
holdout packets.

## Held-out choice quality

The choice score was the feasibility difference minus half the rival public
point difference and the full rival-win difference. Regret is relative to the
highest measured score on each root and averages boards equally. Ranking
credits correctly ordered non-tied observed action pairs and gives half
credit to a predicted tie.

| Method | Utility regret ↓ | Utility ranking ↑ | Actual focal point ranking ↑ |
| --- | ---: | ---: | ---: |
| TRAIN action-kind means | .0521 | 13 / 18 | 19 / 25 |
| Ridge | .0854 | 11 / 18 | 15 / 25 |
| Analytic production and geometry | .1135 | 10.5 / 18 | 12.5 / 25 |
| Public eight-path probe | .1271 | 11.5 / 18 | 12.5 / 25 |
| State-only tie resolved as END | .1609 | 9 / 18 | 12.5 / 25 |

The existing analytic control integrates four rolls with a fixed board and
robber. The small probe searches a direct build or one extra trade after the
root using public stock bounds, then checks the same build opportunities over
eight shared four-roll production paths. It credits the initial-deck VP prior
for BUY. Both controls omit dynamic opponent responses. Inference took about
47 μs p50 for ridge and 89 μs for the probe, measured over the same roots.

Ridge regret increased by .0333 against the action-kind means. Its board
bootstrap interval on regret improvement versus the action-kind means
was [−.1365, .0469]. The intervals versus the analytic control and the probe
also crossed zero. Among exact comparisons against END with a measured
difference, ridge got feasible scoring direction right on 9 of 13 TRADE cases
and 2 of 5 BUY cases. It got actual point direction right on 12 of 16 TRADE
cases and 3 of 9 BUY cases. It selected TRADE at 16 held-out roots, BUY at
five, and END at 14. One rival point comparison differed, and no rival-win
comparison differed. The gate required a positive lower 95% board-bootstrap
bound on regret gain over each comparator. No policy change followed.

## Coverage and reproduction

| Split | Roots | TRADE roots | BUY roots | Three-action menus | Branches |
| --- | ---: | ---: | ---: | ---: | ---: |
| TRAIN | 56 | 33 | 26 | 3 | 460 |
| Holdout | 35 | 25 | 13 | 3 | 292 |

All 13 holdout purchase roots drew real cards from the engine deck. The draws
were five Knights, four Year of Plenty, three Monopoly, and one Road Building.
TRAIN included six VP draws. In 44 of 52 holdout BUY branches, the focal
continuation legally played a card of the root-drawn type by the horizon.
The count tracks type and can include a previously owned card. Four BUY branches
ended in a rival win before the next focal turn. Four futures per saved
checkpoint share one deck realization, so this readout has limited purchase
coverage and substantial finite-future uncertainty. It estimates effects
under the tested continuations.

The ignored artifacts under `runs/first-wave/effects/` include the capture
manifest, per-board digests, exact public menus, paired outcomes, frozen ridge
weights, per-root predictions and metrics. An exact rerun reproduced all 20
board packet digests, the model weights, per-root choices and metrics. The
focused simulator, topology, forecast and action-effect suite passed 43 tests.
Use the pinned Python environment.

```sh
PYTHONPATH=src python -m tools.race_action_effects_study capture --workers 2 --replicates 4
PYTHONPATH=src python -m tools.race_action_effects_study fit
```
