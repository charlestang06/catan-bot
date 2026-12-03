# Reproduce the isolated price comparison

Run from the repository root with the project Python environment and the corrected Catanatron revision `ecf931181b9a65bb4116a2153fb78c16f1438e00`. Use the frozen planner archive and the checked-in development data. The freeze command recomputes all layouts, file digests and the development size prior. It rejects an existing manifest with different bytes. The gameplay commands write separate excluded-smoke and evaluation outputs. Latencies vary across runs and machines.

```sh
replay=docs/experiments/trade-scorer-replay
ablation="$replay/price-ablation"
native=docs/experiments/second-tournament-replay
frozen=runs/second-tournament-replay/policy
mkdir -p "$frozen"
tar -xzf "$native/policy-source.tar.gz" -C "$frozen"
export PYTHONPATH="$PWD/$frozen/src:$PWD/$replay:$PWD/$native"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1

.venv/bin/python "$ablation/freeze.py"
.venv/bin/python "$ablation/run.py" smoke --workers 4
.venv/bin/python "$ablation/run.py" panel --workers 4
.venv/bin/python "$ablation/verify.py" --repeat-first
```

Each case includes the full first divergent actor-visible observation, both offers and their real responses on their respective trajectories, action-history digests before the divergence and at termination, focal seat and lineup, chance seed, and proposal latencies in milliseconds. The verifier can run directly on the archived files. It recomputes both rankers from every saved first divergent state, compares the reported whole-board interval with the per-assignment wins, and optionally repeats the first changed full-game pair of each panel through termination.
