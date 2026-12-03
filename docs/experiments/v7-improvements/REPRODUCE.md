# Reproduce the v8 studies

Start at the repository root with its pinned environment installed (`uv sync --locked --extra dev`). Use the same shell for the setup and chosen study. The v7 comparisons read their simulator, opponents and driver from a clean local checkout. The study scripts write their journals and summaries alongside their sources, so the following commands create a temporary working copy.

```sh
study_root="$PWD"
study_python="$study_root/.venv/bin/python"
study_scratch="$(mktemp -d)"
V7_RELEASE="$study_scratch/v7"
git clone --quiet --no-checkout "$study_root" "$V7_RELEASE"
git -C "$V7_RELEASE" checkout --quiet --detach 8a9f10fbd635aa72d89a89231f3248aa4b426527
git clone --quiet --no-checkout "$study_root" "$study_scratch/v8"
git -C "$study_scratch/v8" checkout --quiet --detach "$(git -C "$study_root" rev-parse HEAD)"
cd "$study_scratch/v8"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
```

For the original v8 panels, select the study revision that preserves the original dispatcher, learned scorer, protected default and regression fixtures. Then restore the experiment policy, which predates integration of the bank-settlement option. Run these commands inside the temporary v8 checkout.

```sh
git checkout --quiet --detach d0d275e06ba0d094387e259d1df949f4cdfd0ecf
gzip -dc docs/experiments/v7-improvements/original-policy.py.gz > src/colonist_rl/planner/policy.py
"$study_python" -c 'import hashlib,pathlib; p=pathlib.Path("src/colonist_rl/planner/policy.py"); assert hashlib.sha256(p.read_bytes()).hexdigest()=="05765aa8d032205a8c2d0c4bad1d18ef8cb54363bff56aaecc749590976d67b1"'
```

The [Road Building](finish/README.md), [named settlement](roads/RESULT.md), [trade timing](trade/REPRODUCE.md), and [learned pricing](pricing/README.md) studies specify their own player imports. The trade-timing archive contains the matching earlier scripts and independent 256-board journal. The [finisher](finish/result.json) and [pricing](pricing/result.json) receipts record the SHA-256 digests against which to compare a rerun.

For current play, use the integrated agent and its simulation commands in the project checkout. The 32-board comparison script assumes the original protected default and learned subclass when it constructs its two arms. Replaying the published 64-game comparison requires the historical checkout above. [Current simulator commands](README.md#running-the-agent-and-reproducing-the-checks)
