# Reproduce v7 against the prior default

The experiment uses the simulator, ordinary trade dispatch and player constructors from the checkout being measured. Start in the release checkout with its locked environment installed. Give each active batch its own output directory. The final score joins the old source with the new source, checks every retained v6 trace against the old default, independently checks every die total and initial deck, and identifies the first differing action or offer in each pair. [Frozen protocol](protocol.md) · [Runner](../../../tools/destination_policy_promotion.py)

First run the old default from a temporary copy of the unmodified v6 commit. Only the research runner and its protocol need to be added.

```sh
release_dir="$PWD"
study=docs/experiments/destination-policy-promotion-2026-12-03
scratch=$(mktemp -d)
mkdir -p "$scratch/v6"
git archive 4d94d3d3f32f5f38beff0e6eac45f6ba1d6de45a | tar -x -C "$scratch/v6"
mkdir -p "$scratch/v6/$study"
cp "$study/protocol.md" "$scratch/v6/$study/"
cp tools/destination_policy_promotion.py "$scratch/v6/tools/"
export PYTHONHASHSEED=0 PYTHONPATH=src:. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
(cd "$scratch/v6" && "$release_dir/.venv/bin/python" -m tools.destination_policy_promotion original --out "$scratch/reference")
```

Next run both production constructors from the release. The focal agent is the real default in the v7 arm. The v6 arm passes only `destination_planning=False`. All three peers at peer tables use the unmodified v5 preset. The runner independently reruns the first board's seat one at both tables in each arm. The score command compares all 128 retained v6 games with the old source.

```sh
.venv/bin/python -m tools.destination_policy_promotion v6 --out "$scratch/release"
.venv/bin/python -m tools.destination_policy_promotion v7 --out "$scratch/release"
.venv/bin/python -m tools.destination_policy_promotion score --out "$scratch/release" --reference "$scratch/reference"
```

The materialized arm journals contain action and offer events for verifying the first divergence. The published compressed journal retains the canonical trace digests, scores, rolls, focal builds and exchanges, route decisions and relevant plan changes. Board and engine indices in the machine-readable evidence are zero-based. Named-site acquisition requires a later observed settlement by the focal seat at that exact vertex. A unique discount requires a completed maritime trade for which only one owned site supplied the recorded rate. Multiple roads to the same site count separately in road statistics and once per assignment in unique-site realization. Comparing sites nominated after diverging trajectories with a v6 game would credit the two players with different selection opportunities. The paired site comparison therefore uses the opening nominations, with the second opening assessed on each matched board and seat after both policies have begun play.

The independent rescore reads the published journal, checks its SHA-256, and reconstructs the wins, capped VP and 20,000 whole-board bootstrap samples for each lineup. It also counts all active primary sites after the return placement, including when the original network remains the preferred approach. For a multi-edge route it follows each remaining named edge, in order, through the focal seat’s actual road purchases and its later settlement at that vertex. [Independent rescore](check_journal.py)

```sh
.venv/bin/python docs/experiments/destination-policy-promotion-2026-12-03/check_journal.py
```
