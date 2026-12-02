# Finish-protected pricing won 27 more matched games than goal-directed trading

The protected proposer won **130 of 384** full games (33.9%), compared with **103 of 384** (26.8%) for goal-directed offers. The paired gain was **7.03 percentage points**, with a 95% whole-board bootstrap interval of **+2.86 to +11.20**. Protected pricing turned 55 goal losses into wins and 28 goal wins into losses. It met every frozen gate for replacing the goal-directed proposer when domestic offers are enabled on this planner. The old priced proposer also won 130 of 384. The guard preserved a demonstrated tactical win, while its incremental full-game win count on the fresh panel was zero. [Paired results](summary.json) · [Frozen gates](protocol.json)

| Opponents and acceptance | Goal wins | Old priced wins | Protected wins | Protected gain vs. goal, pp (95% interval) |
|---|---:|---:|---:|---:|
| Hard, incentive | 29/96 | 39/96 | 39/96 | +10.42 [+1.04, +19.79] |
| Hard, guarded | 30/96 | 34/96 | 34/96 | +4.17 [−4.17, +12.50] |
| Peer, incentive | 24/96 | 30/96 | 30/96 | +6.25 [−2.08, +15.63] |
| Peer, guarded | 20/96 | 27/96 | 27/96 | +7.29 [0.00, +14.58] |
| **Pooled** | **103/384** | **130/384** | **130/384** | **+7.03 [+2.86, +11.20]** |

Both guarded-response cells together gained 11 wins in 192 assignments (+5.73 points, 95% interval +0.52 to +11.46). Dropping any one of the 24 boards left the pooled gain between +6.25 and +7.88 points. The primary interval uses boards as the resampling unit. Individual cells have substantially wider intervals. The estimates apply to these two simulated acceptance rules. [Per-board deltas](summary.json)

## What changed at the trade decision

A proven finish blocked an offer **31 times in 31 assignments**. In their independently replayed old-priced games, recipients accepted 13 of these offers and declined 18. The protected planner won on the veto turn in all 31. The old priced planner also won that turn in all 31. On the other 353 assignments the two selectors returned identical proposals throughout the game. The fresh games therefore establish how often the guard mattered to a decision on these boards. The archived controlled witness establishes why the guard matters tactically. From the same eight-point root, accepting the old price left the player at nine, while the guard preserved the bank trade and road that won on Longest Road. [Guard activations](summary.json) · [Executed witness](../finish-protected-pricing/witness-result.json)

Protected and goal selected different offers in 333 of the 384 assignments. After removing rejected offers and version stamps, the first difference was an accepted exchange in 250 assignments, an ordinary action in 81, and absent in 53. A rejected offer can change later planner decisions through the observation history. The aggregate win gain captures the effect of the full proposer change. [Matched traces](games.jsonl.gz)

| Pooled measure | Goal | Old priced | Protected |
|---|---:|---:|---:|
| Focal offers accepted / sent | 454/631 | 737/1,102 | 724/1,071 |
| Accepted offers followed by own city or settlement that turn | 453 | 732 | 722 |
| Accepted offers paying two cards | 0 | 401 | 398 |
| Proposal median / p95, ms | 0.122 / 2.254 | 0.260 / 7.802 | 0.266 / 7.573 |
| Focal action median / p95, ms | 0.433 / 29.603 | 0.416 / 30.399 | 0.414 / 29.827 |

The two priced arms made the same 7,660 focal proposal attempts each. The small p95 difference between them is observed concurrent-run timing. Goal made 7,736 attempts across its own game histories. [Timing samples](games.jsonl.gz)

## What was held fixed

The 24 boards were chosen before the smoke or panel ran. Each board supplies four focal seats for each of four cells, giving 384 matched assignments per arm. The hard lineup rotates the ordinary planner, finish specialist, and expansion specialist. The peer lineup seats three ordinary planners. All players in a cell use either the archived recipe-and-card incentive response or the production heuristic with the public finish-risk veto. Background players use the archived heuristic offer generator. Setup, spending, and ordinary actions use the earlier study's policy for every arm. Matches share board, seat, opponents, turn-keyed dice and robber draws, and the development deck ordering. Every executed action must be the original object from its legal menu. Every offer must pass the engine-facing public validation. [Frozen protocol](protocol.json)

The protected selector first computes the old price. If there is an offer, it checks the ordinary planner's carried finish proof and then the bounded public win search. A certified route withholds the offer before it can change either hand. The winning routes covered in this panel use bank trades and paid builds. The independent Road Building card experiment has a separate source binding.

Each protected game also computes the old price at every focal proposal opportunity. Where every offer agrees, one complete full-game trajectory supplies both results. The runner replays the old policy from setup whenever the guard changes a proposal. The excluded smoke independently executed all three policies in all four cells and checked each identical path action by action. Proposal-call order alternated in the shadow measurements to balance cache warming. Focal action timings on shared paths reuse the same execution. The uncertainty calculation resamples the 24 whole boards, preserving all related seats and cells. The historical no-focal-offer arm was replaced with old priced in this study to measure the effect of the guard.

## Reproduction

The isolated run used base `db56f6faf9366b70df95e69bb009c2faa91183e5` and the pinned Catanatron 3.3.0 commit `ecf931181b9a65bb4116a2153fb78c16f1438e00`. The overlay imports the archived goal and one-roll risk modules, adds the priced proposer with its guard, and exposes the read-only pending proof. The original priced function bodies, recipient response rules, and matchup helpers agree with the original trading study at `de45b37618d32e241959b3c993fa0b39ce83a488`. The working branch contains concurrent experiments. The commands below restore only the source that entered these games. [Run identity](identity.json) · [Source overlay](source-overlay.patch) · [Control replay](control-replay.json)

From the repository root, check the preserved outcomes with Python. The verifier checks identities and pairings, recomputes the board intervals, and compares the results to the saved summary.

```sh
python3 docs/experiments/protected-price-confirmation/analyze.py smoke
python3 docs/experiments/protected-price-confirmation/analyze.py panel
```

To repeat the games, use a Python environment containing the repository’s locked dependencies and verified simulator. Set `sim_python` to its absolute interpreter path.

```sh
repo=$PWD
study=docs/experiments/protected-price-confirmation
snapshot=$(mktemp -d)
git archive db56f6fa src tools uv.lock | tar -x -C "$snapshot"
patch -d "$snapshot" -p1 -i "$repo/$study/source-overlay.patch"
mkdir -p "$snapshot/$study"
cp "$study/protocol.json" "$snapshot/$study/"
cp tools/protected_price_study.py "$snapshot/tools/"
cd "$snapshot"
export PYTHONPATH=src:.
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
"$sim_python" "$repo/$study/analyze.py" smoke --check-source . --replay-original-controls
"$sim_python" -m tools.protected_price_study smoke --workers 4 --out "$snapshot/out/smoke"
"$sim_python" -m tools.protected_price_study panel --workers 6 --out "$snapshot/out/panel"
```

Raw per-assignment outputs can be combined by passing `--archive-run` and the corresponding output directory to the analyzer. The saved analysis uses the exact observed wall-clock times, which vary on rerun. [Analysis](analyze.py) · [Game journal](games.jsonl.gz) · [Smoke summary](smoke/summary.json)
