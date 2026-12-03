# Paired full-game continuations from STAC league play

Five four-player STAC Season 2 League 5 games supplied three decisions each. We compared the recorded action with the frozen planner's action from the same position. The same focal policy, opponent lineup and eight paired chance tapes played out the rest of each game. Historical wins and replayed moves after the selected decision do not contribute to these outcomes.

| Decision | Roots with a different choice | Human focal wins | Planner focal wins | Planner minus human, percentage points | 95% layout bootstrap interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| First settlement | 4/5 | 18/40 | 15/40 | −7.5 | −55 to +27.5 |
| First paid build or development purchase | 2/5 | 12/40 | 9/40 | −7.5 | −22.5 to 0 |
| First completed domestic trade | 5/5 | 14/40 | 12/40 | −5 | −25 to +15 |

All 120 paired comparisons finished. Identical choices shared the same simulated outcome on 32 tapes, giving 208 distinct complete simulations. Each interval resamples the five game layouts, preserving all eight tapes per decision. The preregistered noninferiority assessment requires at least ten layouts. All three assessments are inconclusive. At the selected domestic root, a funded offer receives conditional acceptance in each arm. These results measure the decisions under that assumption and the specified continuation policies.

The compressed JSONL has one object per game, decision and tape. It includes both choices, winners, root responses, turn counts, role assignments, the tape seed, common-turn dice checks, decision latency, and hashes of the source snapshot, protocol and runner. Only the designated actor's win counts. The input pickle digest identifies the snapshot from this run. Pickle serialization and wall-clock latency can vary across runs. The archive SHA-256 is `fe21b426cebba688dd745e1bc493df05242afc1db57b0f701698ae17d5db0fba`.

## Reproduce

From the repository root, use the corrected engine pin and existing Python environment documented in the experiment. The native replay loader checks the adjacent tournament replay archive data against the published hashes before generating roots. Use a fresh output directory for each new run.

```sh
experiment=docs/experiments/second-tournament-replay
run_dir=runs/second-tournament-replay
mkdir -p "$run_dir/policy"
tar -xzf "$experiment/policy-source.tar.gz" -C "$run_dir/policy"
export PYTHONPATH="$run_dir/policy/src" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$experiment/stac_native.py" --roots "$run_dir/stac-roots" --out "$run_dir/rebuilt-actions.jsonl.gz"
.venv/bin/python "$experiment/continuations.py" --roots "$run_dir/stac-roots" --out "$run_dir/paired-reproduction" --jobs 4
```

The runner writes a JSON file per pair and a summary into the output directory. The compact release archive contains the same case objects sorted by game, decision and tape.
