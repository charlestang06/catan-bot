# Reproduce the build-value pricing study

Use the repository root, Python 3.11+ and the project lock. The baseline for these comparisons is the archived v5 planner with its protected pricing and usual setup, responses and ordinary moves. GitHub main at `628fe868` shipped the v3 ordinary planner. The archive contains the v5 implementation and geometry helpers used by every primary arm. Source, engine, board and parameter hashes are part of the [inference lock](gameplay/inference-lock.json).

```sh
uv sync --locked --extra dev
study=docs/experiments/trade-build-value
frozen=runs/second-tournament-replay/policy
mkdir -p "$frozen"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$frozen"
export PYTHONPATH="$PWD/$frozen/src:$PWD/$study"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python -m unittest discover -s "$study" -p 'test_*.py'
.venv/bin/python "$study/verify_live_policy.py"
```

For a quick historical check, the following commands use only the committed actor data. The first two read the original STAC game split and reproduce trade-level probabilities and labels. The third reconstructs the actor's immediate affordable purchase set to explain historical forecast errors. [Historical evaluation](human-transfer/README.md)

```sh
.venv/bin/python "$study/human_transfer.py" development
.venv/bin/python "$study/human_transfer.py" holdout
.venv/bin/python "$study/affordance_check.py"
```

The [main trial](gameplay/REPRODUCE.md) includes the smoke, 32-board pilot, 525-board confirmation and the two 128-board comparisons holding planner value fixed. Its runner can resume from per-seat checkpoints. The [independent verifier](verification/README.md) checks case identities, menus, complete assignment coverage and intervals. Replaying a prescribed game should reproduce actions and winners. Measured latencies depend on host load.

The [single-offer intervention](intervention/REPRODUCE.md) changes the first differing offer, then uses the same subsequent policy and common future chance across branches. The [affordability experiment](affordable-forecast/README.md) reuses the first 64 confirmation boards, checks its first differing offer against the original scorer at the same position and reports its own panel.

The opt-in actor below maintains its public history through the ordinary driver methods. Use one object per seat per game, ask for at most one proposal at the first eligible post-roll window, and resolve replies using the ordinary legal action menu. The driver continues to call its ordinary action method for setup, rolls, forced decisions, incoming replies and normal turns. In the four excluded smoke games these two entry points reproduced the scorer's full trajectories, prices, resolved replies, builds and winners.

```python
from live_policy import TournamentBuildValuePolicy

policy = TournamentBuildValuePolicy()
# Called by the turn driver on the acting seat's public observation.
# offer = policy.propose(view)
# action = policy.act(view)
```

To regenerate the summary figure, use base R, `jq` and Poppler's `pdftoppm` from the study directory after the two confirmation comparisons have been summarized.

```sh
(cd "$study" && Rscript --vanilla plot_results.R)
```

## Clean export verification

A fresh Git export of `f14e0aa7` passed all five project gameplay tests selected by the gameplay marker and all 15 focused forecast, candidate and comparison tests. The ordinary policy entry points reproduced all four smoke trajectories. Re-running the two human splits, affordability checks, recipient analysis and secondary comparisons regenerated ten saved artifacts byte for byte. Using only the export and its thawed v5 archive, the independent confirmation verifier recomputed 29,464 fallback forecasts, 1,561 first differences and 17 archived menus, as well as the complete paired win results. The [confirmation receipt](verification/confirmation-verification.json) also records separate end-to-end reruns on the two prescribed confirmation seats.
