# Division 1 opening opponent

The Practice opening model learned from the first two settlements and roads of all four players in 70 TwoSheep Champs Season 35 Division 1 games. Its two conditional-choice models rank the legal settlement vertices and road edges. Each model saw 560 human decisions during fitting. The 35 evaluation games were assigned by the same fixed game-ID split used for the championship spending study. They come from the same previously studied season and can include the same competitors. [Tournament archive](../../tournament-replays-2026-12-02/RESULT.md) · [Game split](../../trade-scorer-replay/tournament-spending/split.json)

| Exact human target on held-out games | Learned opponent | V8 | Mean rank of the human pick under the learned model |
| --- | ---: | ---: | ---: |
| Settlement | 136/280 (48.6%) | 101/280 (36.1%) | 2.35 |
| Road | 183/280 (65.4%) | 147/280 (52.5%) | 1.43 |

Each prediction was made on the actual human draft prefix. The next human placement was then executed in the corrected native engine. All 1,680 legal-menu counts, coordinates and all second-settlement resource grants matched the stored games. This measures how often an opponent picks the same location as a tournament player on the same board. A match against the model remains a game against a simulated player. [Evaluation results](opening-results.json)

Settlement features cover production by resource, complementarity with the player's first site, board scarcity, dice-number coverage, ports, potential expansion and the second placement's starting resources. Road features describe expansion sites one or two more edges away, their production and ports, and competition from public rival roads. Training uses a conditional multinomial likelihood over each original menu with fixed L2 regularization of 2 on training-standardized coefficients. Game IDs, future placements, competitor identities and standings are excluded from model inputs. The packaged weights score live menus without loading the corpus. An exact utility tie favors the underlying planner's legal choice. [Runtime scorer](../../../../src/colonist_rl/planner/human_opening.py) · [Fitted weights](../../../../src/colonist_rl/planner/human_opening_v1.json)

To reproduce, run from the repository root.

```sh
PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python docs/experiments/jsettlers-human-match/human_opponents/fit_opening.py
```
