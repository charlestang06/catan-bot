# Train the released two-player HexN policy

From the project root, use the pinned project environment and a C++17 compiler for HexSet's native extension. For HexN 0.54.0 and HexSet 1.33.0, released on November 9, 2026, the day of the paper, run the following commands. The runner fetches the two public, GPL-3.0-only checkouts under `runs/hexn-reproduction/paper-upstream`, executes the author's PPO implementation from random weights, and saves the manifests, checkpoints, per-iteration logs and game records in `runs/hexn-reproduction/paper-zero`.

```sh
uv sync --extra dev
.venv/bin/python -m tools.hexn_upstream --profile paper --fetch
```

For the November 25 release of HexN 0.59.1 with HexSet 1.43.0 and its eight-update pilot, run the following commands. These use separate source and training directories. The friendly robber behavior differs. HexSet 1.33 protects opponents on two points from the robber. HexSet 1.43 also protects the moving player's hexes when they have two points. [Paper-day trainer](https://github.com/0xBrsm/HexN/tree/aee4336bed7b3e6ba108a3c3382bd97718eb6570) · [Paper-day engine](https://github.com/0xBrsm/HexSet/tree/8b9979fd14e18cd1d71ab1116ac0b55802c29878) · [Rule change](https://github.com/0xBrsm/HexSet/blob/fdea7029cb8484dfb882a385138083b215d8ecaa/CHANGELOG.md#1370)

```sh
.venv/bin/python -m tools.hexn_upstream --fetch
.venv/bin/python -m tools.hexn_upstream --run-dir runs/hexn-reproduction/zero-pilot --iterations 8
.venv/bin/python -m tools.hexn_duel --checkpoint runs/hexn-reproduction/zero-pilot/iter-00008.pt \
  --boards 4 --seed 426121100 --resume --journal runs/hexn-reproduction/pilot-setup.games.jsonl \
  --output runs/hexn-reproduction/pilot-duel.json
```

To use previously fetched pins, supply `--sources /path/to/checkouts`. The directory must contain `HexN` and `HexSet`. Rerunning the same command continues an interrupted run from its checkpoint, or verifies the artifacts of a finished run. The default two-update run produces `runs/hexn-reproduction/zero-smoke/latest.pt`. The PyTorch and NumPy versions, CPU architecture, model tensor checksum, and logical game-record checksums are in each run's `training-summary.json`. Checksums over tensors and records exclude filesystem paths, archive timestamps, and timings.

Compare a fresh run against the included receipts on this machine with the following commands. Other PyTorch builds or hardware can produce different tensors.

```sh
cmp runs/hexn-reproduction/paper-zero/training-summary.json docs/experiments/hexn-reproduction/upstream-paper-smoke.json
cmp runs/hexn-reproduction/zero-smoke/training-summary.json docs/experiments/hexn-reproduction/upstream-smoke.json
cmp runs/hexn-reproduction/zero-pilot/training-summary.json docs/experiments/hexn-reproduction/upstream-pilot.json
```

## Training configuration

The two-player HexN-Zero architecture uses contract 9d, 828 observation features, three graph message rounds of width 64, and 267,008 parameters. The fixed HexSet deal has a 15-point target, discards above nine cards, friendly robber, balanced dice, spiral number placement and bank/port trades. Both seats learn, and both have domestic offers disabled. The optimizer starts at a learning rate of 0.0006 with four PPO epochs, unit discount, GAE λ of 0.9, PPO clip of 0.2, entropy weight of 0.01, value weight of 0.5, and a KL stopping threshold of 0.02. [Paper, Methods](https://hexn.brsm.dev/papers/StMarie2026-TwoPlayerCatan.pdf) · [Pinned training code](https://github.com/0xBrsm/HexN/tree/b1562f607c88478685705e4bf0eb48eded8d5d57) · [Pinned engine](https://github.com/0xBrsm/HexSet/tree/fdea7029cb8484dfb882a385138083b215d8ecaa)

The default smoke uses 8 games per update, 256 positions per minibatch, and a single CPU collector. The eight-update pilot uses the same seed and repeats the smoke's first two updates. Inspect `turn_limit` in the report. HexSet's PPO collector ends a game at 300 turns, and an untrained network frequently reaches that limit before either player wins. The upstream iteration log's `truncated` field counts a separate action limit. The audit reads each archived outcome to distinguish actual wins from both limits.

| Run | PPO updates | Games | Training positions | Games reaching 15 points | Games reaching turn limit |
|---|---:|---:|---:|---:|---:|
| [November 9 release](upstream-paper-smoke.json) | 2 | 16 | 11,732 | 5 | 11 |
| [November 25 release](upstream-smoke.json) | 2 | 16 | 11,647 | 5 | 11 |
| [November 25 pilot](upstream-pilot.json) | 8 | 64 | 44,356 | 33 | 31 |

Replaying the November 9 release's records through `hexset.record.replay` verified 11,915 actions, the recorded chance, and both seats' final point totals in all 16 games. The 64 later-release games passed the same check across 45,254 actions. Two independent launches of the two-update November 25 configuration produced identical archived game contents, optimizer-batch fingerprints and final model tensors.

The 64-game run logged 931 seconds of elapsed time (15.5 minutes) on the local arm64 CPU while other experiments were running. Each update's collection and optimizer times are in the generated `zero-pilot/log.jsonl`. Benchmark the actual device and batch sizes before budgeting a larger run.

For a larger fixed-batch run, specify the workload and give it a fresh directory. The following example requests 800 iterations of 4,000 games with minibatches of 65,536 positions. Size the lane, microbatch and worker counts for the machine.

```sh
.venv/bin/python -m tools.hexn_upstream --profile paper --run-dir runs/hexn-reproduction/zero-fixed-batch \
  --iterations 800 --games-per-iteration 4000 --minibatch 65536 \
  --lanes 128 --micro-batch 256 --collect-workers 8 --device cuda
```

The published Zero run ramped its batch size through iteration 665 and used 4,000 games per iteration thereafter. The public trainer retired that ramp. Zero also halved its learning rate based on matches against the authors' unreleased Rehex opponent, and its observation gained a seat-position feature at iteration 625. This recipe uses a constant rate and the final 9d observation throughout. The study's ladder player further required the HexN-Human and HexN-Zero parent policies, ensemble distillation and more training. The authors withheld the trained networks and the private four-player imitation dataset. [Paper, Methods and Data and code](https://hexn.brsm.dev/papers/StMarie2026-TwoPlayerCatan.pdf) · [Public trainer's retired settings](https://github.com/0xBrsm/HexN/blob/b1562f607c88478685705e4bf0eb48eded8d5d57/hexn/run/manifest.py)
