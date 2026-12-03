# Reproduce the trade pass experiment

Start at the repository root with the locked Python environment. The baseline for deployment is the v6 source published in commit `06916b52874562dca96bb05420096add932fba4a`. The development environment uses the earlier v5 source and a shared random tie-break rule. The study keeps the two runtimes in separate Python processes. [Protocol](protocol.json)

```sh
uv sync --locked --extra dev
study=docs/experiments/trade-pass-value
v5=runs/second-tournament-replay/policy
v6=runs/trade-pass-value/default-target
mkdir -p "$v5" "$v6"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$v5"
tar -xzf "$study/default/planner-source.tar.gz" -C "$v6"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
```

1. Fit on the 96 development assignments, with four paired send/pass futures per sampled position. The [model guide](model/README.md) covers the excluded smoke run, cached sampler, coefficients and independent feature checks.
2. Run the [v5 smoke, pilot and confirmation](gameplay/REPRODUCE.md) using the archived simulator source and shared tie breaks. Run the [native v6 panels](default/REPRODUCE.md) in the other runtime. Every full-game comparison includes all four focal seats per board. Archive hashes, winner counts, discordant outcomes and first changed proposals are verifiable from the saved public cases.
3. Use the following commands to reproduce the independent counterfactual and historical checks. The holdout driver verifies the original fit, physical boards and inference sources. It uses the original root sampler on new assignments. The human check follows the seven previously studied STAC boards and scores only observed directed proposals for human price/recipient agreement.

```sh
export PYTHONPATH="$PWD/$v5/src"
.venv/bin/python "$study/holdout/freeze.py"
.venv/bin/python "$study/holdout/run.py" --workers 2
.venv/bin/python "$study/holdout/score.py"
.venv/bin/python "$study/holdout/components.py"
.venv/bin/python "$study/holdout/verify_holdout.py"
export PYTHONPATH="$PWD/src"
.venv/bin/python "$study/human_replay.py"
.venv/bin/python "$study/package-adapter.py"
for panel in corpus smoke confirmation replication; do
  .venv/bin/python "$study/verify_package.py" "$panel"
done
.venv/bin/python -m pytest -q tests/test_learned_trade_planner.py tests/test_finish_protected_priced_trade.py tests/test_incoming_trade_risk.py
(cd "$study" && Rscript --vanilla plot_results.R)
```

The check on recorded human decisions compares both v6 implementations at all 2,962 native views and checks all 2,823 ordinary decisions. The full-game package check compares the source distribution's optional planner with the frozen research arm on four excluded native smoke seats and four prescribed native confirmation or replication seats, including every submitted price, reply, action-history digest and terminal result. Wall-clock latencies vary with hardware.

## Optional v6 integration

The standalone commit `ab93442e` contains the optional installed planner and its regression tests. It can be reviewed independently of the experiment driver and training inputs. It adds a subclass with the ordinary v6 methods, a guarded learned proposal method and the eight frozen STAC price weights. Importing the optional policy requires only the installed package. It uses the actor's public observations and private hand in the same way as the tested planner. [Packaged proposer](../../../src/colonist_rl/planner/learned_trade.py)

```python
from colonist_rl.planner.learned_trade import LearnedTradePlanner

policy = LearnedTradePlanner()  # One instance per seat per game.
offer = policy.propose(view)    # First eligible post-roll proposal window.
action = policy.act(view)       # Ordinary or response decision on its current view.
```

The research pass rule sits on top of that price policy. The separate v6 bridge, frozen model and decision function are available for testing it against the same incoming offers and ordinary planner. [Optional research gate](default/bridge.py) · [Pass rule](model/pass_model.py)

The package built with `uv build --offline --wheel`. The optional proposer executed the expected legal sheep-for-brick exchange from STAC development game 1, event 25, when loaded from that wheel outside the checkout. All 13 focused tests for the installed proposer, finish protection and incoming-trade risk passed. The full project suite reported 2,186 passed, four skipped, 48 subtests passed and six failures. Running those six tests on a clean export of published v6 reproduced all six failures. One pins an older upstream native-player file hash and five public-fact replay tests expect a different Catanatron revision. Both experiment runtimes check the actual corrected engine identity before collecting games. [Suite and wheel verification](package-tests.json)

During the study, main advanced to `4d94d3d3`, which adds an experimental bank-settlement option whose default is off. In a Git checkout containing that revision and `ab93442e`, run `.venv/bin/python "$study/rebase_check.py"` to repeat the compatibility check. It exports that main revision into a temporary directory, applies the standalone optional scorer there, runs 17 tests and repeats four native control games and six learned games against the frozen original results. It also checks parity on all 2,962 recorded public decision views. [Main compatibility receipt](package-new-main.json)

## Verification from a clean export

A clean Git archive of `60e308361c929b3b10bfe7b180f112f412bd07f3` supplied all study sources, frozen policies and cases. The verifier used the locked interpreter and refused access to source or data in the working checkout. Across 31 commands it reproduced 33 archived results byte for byte, including the model fit, independent offer predictions, all full-game win tables and confidence intervals, the packaged scorer's eight complete games and the chart. The 13 package, finish and incoming-risk tests and the three native bridge tests passed. The receipt records each command and the SHA-256 of its checked outputs. [Clean-export verification](clean-verification.json)
