# Reproduce the trade-timing study

From the repository root, the checked-in four-arm journal can be scored using NumPy. Recounting the tournament archive also requires Git object 94384e81. Both commands operate on the study's own output files.

```sh
study_python="${study_python:-$PWD/.venv/bin/python}"
trade_study="$PWD/docs/experiments/v7-improvements/trade"
export PYTHONDONTWRITEBYTECODE=1
"$study_python" "$trade_study/analyze.py"
"$study_python" "$trade_study/recount_replays.py"
```

For full-game reproduction, first follow the [shared environment setup](../REPRODUCE.md) to create the clean v7 checkout and select the pinned Python environment. The freeze verifies the simulator package, playing sources and their lockfile. The 114 KiB historical-input archive contains the exact predecessor runner, study inputs and independent confirmation journal. The following commands use a new temporary directory and run at most three single-thread workers.

```sh
release_dir="$V7_RELEASE"
trade_study="$PWD/docs/experiments/v7-improvements/trade"
trade_scratch="$(mktemp -d)"
new_study="$trade_scratch/docs/experiments/v7-improvements/trade"
mkdir -p "$new_study"
cp "$trade_study/"*.py "$trade_study/"*.md "$trade_study/freeze.json" "$new_study/"
tar -xzf "$trade_study/historical-inputs.tar.gz" -C "$trade_scratch"
export PYTHONPATH="$release_dir/src:$release_dir" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
"$study_python" "$new_study/observed_prices.py" "$release_dir/datasets/stac-decisions-v1"
"$study_python" "$new_study/study.py" run --workers 3
"$study_python" "$new_study/analyze.py"
"$study_python" "$new_study/pool_replication.py"
"$study_python" "$new_study/trace_cases.py"
"$study_python" "$new_study/selected_refusal.py"
cmp "$trade_study/games.jsonl.gz" "$new_study/games.jsonl.gz"
cmp "$trade_study/summary.json" "$new_study/summary.json"
cmp "$trade_study/replication.json" "$new_study/replication.json"
cmp "$trade_study/case-traces.json" "$new_study/case-traces.json"
cmp "$trade_study/selected-refusal.json" "$new_study/selected-refusal.json"
```

To recompute the pooled replication from saved outcomes alone, replace the full-game run in the scratch directory with `cp "$trade_study/games.jsonl.gz" "$new_study/"`, then run `pool_replication.py`. The condensed case-trace replay runs the two policies from the same start and requires a complete game digest match before writing the corresponding turn. Refusal-only traces record the refused party and the backup trade separately.
