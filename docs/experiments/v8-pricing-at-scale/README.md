# Learned offer pricing on 256 fresh v8 boards

The v8 planner won 88 of 256 games with learned fallback pricing and 82 with protected city and settlement pricing. Learned pricing is the merged release default. The six extra wins give a **+2.34 percentage-point** difference. The paired 95% interval runs from **−3.52 to +8.20 points**, leaving uncertainty about the size and direction of the v8 benefit. Both policies played the same focal seat, board and chance sequence against the same three opponents in each pair.

| Simulated opponents | Boards | Protected v8 wins | Learned v8 wins | Difference in win rate | Paired 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Both fields | 256 | 82 (32.03%) | 88 (34.38%) | +2.34 pp | −3.52 to +8.20 pp |
| Three protected v7 planners | 128 | 35 (27.34%) | 37 (28.91%) | +1.56 pp | −6.25 to +9.38 pp |
| One protected v7 planner, one ore–wheat–sheep specialist, one port specialist | 128 | 47 (36.72%) | 51 (39.84%) | +3.13 pp | −5.47 to +11.72 pp |

Learned pricing gained 33 wins and lost 27 on the matched boards. Both policies won on 55 boards and lost on 141. Their public action or offer sequences differed on 251 boards. Opponents accepted 654 of 1,246 learned fallback offers. Including standard offers, opponents accepted 1,099 of 1,897 proposals from the learned planner and 469 of 659 from the protected-price planner.

## Did the v8 moves improve the win rate?

| Pricing held fixed | V7 wins | V8 wins | Games with different winners | Games with different actions or offers |
| --- | ---: | ---: | ---: | ---: |
| Learned (release default) | 88/256 | 88/256 | 0 | 0 |
| Protected | 82/256 | 82/256 | 0 | 1 |

One protected-price game explains the movement difference. At seven points both agents played Road Building. V7 used its first free road on edge 26 and won on turn 79. V8 used edges 67 and 66, claimed Longest Road and settled vertex 50 to win on turn 71. Under learned pricing, every action and offer matched on this panel. The finisher can save a game from going another round, but the panel recorded no change in who won. [Verified protected-price route](version-comparison/README.md) · [Released learned-price players](release/README.md)

## Evidence from larger v7 experiments

The earlier v7 confirmation found a +7.16-point gain (95% interval +4.43 to +9.90) across 384 boards with all four focal seats on each. That estimate falls within the interval from the fresh v8 panel, which uses one focal seat per board. These experiments leave open how much the gain changes between versions. All four seats here were simulated. Tournament-player win rates and reactions to these offers remain unmeasured.

## What was measured

The 512 complete games used 256 distinct layouts with no overlap with the 545 layouts checked from prior v7 pricing and adoption experiments and the earlier v8 compatibility panel. Each field had exactly 32 games per focal seat per arm. The production policies shared movement, the immediate Road Building finish, the default bank-settlement option of off and one proposal opportunity per eligible turn. The learned variant could add a resource price and recipient when protected pricing passed. All four players could propose and respond.

The 95% intervals use 20,000 paired bootstrap samples of whole boards within field and focal seat. Every game reached the simulator's winning score, with agreement between the players’ observed scores and the native engine. Every pair shared a development deck and dice across their common turns. The journal includes scores for all four seats, offers, acceptances, the dice sequence and a digest of every action and offer.

## Reproduction

For the original freeze, use evidence commit `30d74e6` in a separate checkout. Its default constructors reproduce the original pricing assignments. The merged player also supports explicit pricing for each arm. The gameplay sources are from commit `174dcc2af5d642fbbc61398f3ae5133d83305c3f`. The frozen runtime records Python 3.13.2, NumPy 2.5.4, Catanatron 3.3.0 at `ecf931181b9a65bb4116a2153fb78c16f1438e00` and SHA-256 digests of the experiment and imported game sources. Run the following from the repository root with Git history available.

```sh
git worktree add --detach ../v8-pricing-frozen 30d74e6
cd ../v8-pricing-frozen
uv sync --frozen
export PYTHONPATH=src:.
.venv/bin/python docs/experiments/v8-pricing-at-scale/run.py score
.venv/bin/python docs/experiments/v8-pricing-at-scale/run.py replay
.venv/bin/python docs/experiments/v8-pricing-at-scale/run.py play --workers 5
```

`score` checks the archived 256 pairs and recomputes the reported bootstrap. `replay` regenerates both arms for the two preselected boards and checks their complete game records. `play` regenerates the full experiment using one resumable checkpoint per board under `runs/v8-pricing-at-scale/`. An empty `--cache` directory starts a clean run. The existing freeze is sufficient for all three commands. Regenerating the freeze in a clean copy additionally requires the historical board books at commit `a0d4876ab3f3726471fede7e0c9ad35c43d40b92`.

[Protocol](PROTOCOL.md) · [Frozen boards and source identities](freeze.json) · [Per-game records](games.jsonl.gz) · [Scored results](summary.json) · [Repeat-game verification](replay-check.json)
