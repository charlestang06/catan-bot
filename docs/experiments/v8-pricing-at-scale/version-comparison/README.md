# Protected-price v7 versus v8

The released v7 movement planner and v8 movement planner each won **82 of 256 games (32.0%)** on the same boards, in the same focal seats and against the same opponents. Both focal players used protected pricing and one proposal window. All 256 games produced the same winner across versions. This comparison isolates movement under that pricing setting. The parent experiment tests learned pricing separately.

| Opponents | Boards | V7 wins | V8 wins | Focal wins gained / lost | Changed action-and-offer traces |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v7 peers | 128 | 35 (27.3%) | 35 (27.3%) | 0 / 0 | 1 |
| V7, ore–wheat–sheep and port specialists | 128 | 47 (36.7%) | 47 (36.7%) | 0 / 0 | 0 |
| Combined | 256 | 82 (32.0%) | 82 (32.0%) | 0 / 0 | 1 |

The paired win difference was 0 percentage points. Every observed board-level win difference was zero, so the stratified 95% bootstrap interval collapsed to [0, 0] and the exact sign-test p-value was 1. Under an independent, exchangeable-board model, zero changes in 256 games gives a one-sided exact 95% upper bound of **1.16%** on the frequency of a changed focal outcome in this opponent mix. The games measure performance against these simulated policies.

## The game that finished sooner

On peer board **986754154**, seat 1 held seven own victory points after the roll on turn 71. Both versions played Road Building. Released v7 placed its first free road on edge 26 and eventually won on turn 79. V8 used edges **67 and 66** to claim Longest Road, then built on **settlement site 50** to reach ten immediately. The other players saw eight fewer dice rolls and two fewer turns per seat. Appending these exact actions to the shared v7 prefix reproduces the complete published v8 action-and-offer SHA-256. The other 255 games matched on every action and offer, dice record and terminal score. [Route verification](route-proof.json)

Across the 256 released-v7 trajectories, the focal player could legally play Road Building at seven to nine known points on **38 decision menus across 14 games** (20 distinct board-turns). The public search certified a win at four card menus on four boards. Three of those players already won that turn, through a city, a knight play or a settlement. The fourth was the turn-71 finish above. A further 21 free-road placement menus occurred across 10 games. One continuation had a certified finish, on the same turn-71 board. Each menu count includes repeated decisions on the same turn, which is why the distinct board count matters. [Counts and paired results](summary.json)

## Reproduction

Use the gameplay and pricing harness from the parent protocol's pinned v8 integration snapshot and the project’s locked environment. Run from the repository root with the parent freeze and game archive available. The historical v7 source object must be in Git. The runner loads that policy directly after verifying its SHA-256. The two protected versions use the same deck, turn-indexed dice, steal schedule and proposal cadence. The original receipt was recorded before gameplay. The published runner adds a lint annotation on the line that loads the hash-verified Git blob. Removing the annotation reproduces the original source digest, and the parsed Python syntax trees are identical. [Protocol](PROTOCOL.md) · [Original receipt](preregistration.json) · [Published runner receipt](freeze.json) · [Parent protocol](../PROTOCOL.md)

```sh
comparison=docs/experiments/v8-pricing-at-scale/version-comparison
git worktree add --detach ../v8-version-frozen 30d74e6
cp -R "$comparison" "../v8-version-frozen/$comparison"
cd ../v8-version-frozen
uv sync --frozen
export PYTHONPATH="$PWD/src:$PWD"
.venv/bin/python "$comparison/run.py" play
.venv/bin/python "$comparison/score.py"
.venv/bin/python "$comparison/run.py" replay
.venv/bin/python "$comparison/verify_route.py"
```

Every board's action-and-offer digest, full indexed dice sequence, deck digest, terminal scores, offer counters and focal high-score Road Building decisions are in the compressed v7 journal. The replay check reproduced the complete journal records for the preselected first game in each field. The final route verification replays only the original v7 game, then hashes the proposed winning suffix against v8's recorded digest. [V7 journal](v7-games.jsonl.gz) · [Replay check](replay-check.json) · [V8 pricing journal](../games.jsonl.gz)
