# Reproduce the additional-candidate study

Use this experiment's checkout and locked project environment. The baseline recipe, economic continuation and corrected Catanatron pin are shared with `4a066a39`. The overlay containing the qualified hard pool, replay fixture readers, and retained grant-order scorer was committed with `d8ce45fa`. The full-menu mode in `opening_slate` is opt-in.

From the repository root, make an isolated scratch copy, unpack the per-assignment journals and independently verify the saved outcomes.

```sh
repo=$(git rev-parse --show-toplevel)
study="$repo/docs/experiments/fifth-opening-candidate"
scratch=$(mktemp -d)
cp -R "$study" "$scratch/study"
cd "$scratch/study"
shasum -a 256 -c --quiet CHECKSUMS.sha256
tar -xzf cases.tar.gz
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$repo:$repo/src"
py="$repo/.venv/bin/python"
"$py" analyze.py smoke
"$py" analyze.py fresh
"$py" analyze.py stratified
"$py" tournament_check.py tournament
"$py" seat4_grants.py
"$py" balanced.py verify balanced-smoke
"$py" balanced.py verify balanced-fresh
"$py" shared_arms.py
```

Recompute the public supply strata and run new simulations from the sealed inputs. The balanced trigger command counts nomination misses in the primary panel before running that independent comparison. The public-transition and resource-affordability checks use development menus and synthetic hands.

```sh
"$py" freeze.py > regenerated-protocol.json
cmp protocol.json regenerated-protocol.json
"$py" verify_forecast.py
(cd "$repo" && PYTHONPATH="$repo/docs/experiments/competitive-opening-2026-12-02/hybrid:$repo:$repo/src" "$py" "$scratch/study/verify_slate.py" "$scratch/slate-parity.json")
"$py" harness.py smoke new-smoke --workers 4
"$py" harness.py fresh new-fresh --workers 6
"$py" harness.py stratified new-stratified --workers 6
"$py" tournament.py new-tournament --workers 6
"$py" tournament_check.py new-tournament
"$py" balanced.py trigger fresh
"$py" balanced.py smoke new-balanced-smoke --workers 4
"$py" balanced.py fresh new-balanced-fresh --workers 6
```

Run directories are write-once. Replays should reproduce choices, roll sequences, action digests and winners. Measured latency depends on CPU load. The protocols specify board ranges, chance domains, decision thresholds and clustering. The human boards are deliberately counted as two maps, independently of how many alternative continuations were played.
