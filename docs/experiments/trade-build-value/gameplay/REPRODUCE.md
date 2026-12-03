# Reproduce the terminal-game test

The protocol freezes the actual board layouts, chance seeds, rotating focal seats and rival lineups. The inference lock binds the model sources and weights, the corrected Catanatron installation, the v5 reference and the runners. Read the commands from the repository root, using the locked project environment with Python 3.11 or later.

```sh
uv sync --locked --extra dev
study=docs/experiments/trade-build-value/gameplay
snapshot=runs/second-tournament-replay/policy
mkdir -p "$snapshot"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$snapshot"
export PYTHONPATH="$PWD/$snapshot/src"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1

.venv/bin/python "$study/freeze.py"
.venv/bin/python "$study/run.py" lock
.venv/bin/python "$study/run.py" smoke --workers 4
.venv/bin/python "$study/run.py" pilot --workers 6
.venv/bin/python "$study/run.py" confirmation --workers 6
.venv/bin/python "$study/summarize.py" smoke
.venv/bin/python "$study/summarize.py" pilot
.venv/bin/python "$study/summarize.py" confirmation
```

The run resumes after an interruption from validated board-seat checkpoints in `runs/trade-build-value`. Each arm uses the same public board and chance seed for a given seat. All 525 confirmation boards contribute four assignments to the full-versus-learned and full-versus-v5 contrasts. All 128 boards of the attribution panel have all four seats for the full, terms and fixed-prior comparisons. The same first 128 boards are part of the 525. Separate smoke, pilot and attribution counts prevent counting a board or game twice when reporting an outcome.

## How the games are coupled

The focal player's ordinary v5 policy acts and responds on every arm. Its warmed finish proof is shared while arms have identical histories. The proposer only reads that proof. At every shared offer window, the driver calls each underlying proposal implementation and checks its chosen offer against the exact menu and affordability constraints. The driver also checks preserved incumbent sends and identical participation with the original frozen learned proposer, including on each divergent trajectory. If two rankers disagree, the driver deep-copies the entire simulator, RNGs, carried policy state and public trackers before applying either choice. It resolves each actual recipient response and plays every resulting trajectory to a winner. Arms that keep choosing identical offers share the same terminal observation and trace. A separate v5 run checks common public setup and turn-indexed dice, plus action and offer histories up through the first different proposal. A standalone smoke comparison also starts individual arms from reset. [Game driver](trial.py) · [Runner and standalone checks](run.py)

Even-numbered board seeds have three full v5 rivals. Odd-numbered seeds have one v5 player, one ore–wheat–sheep specialist and one port specialist. Each v5 rival uses v5 for ordinary decisions, its own protected offers and incoming trade replies. The two specialists use their profile for setup and play, the goal-directed proposer for their own offers, and a decision-seeded heuristic for replies. Simultaneous copies of the same policy on different seats have separate state. Only the active player's own observations feed its forecast tracker, including when it is asked for a trade response.

Every focal proposal latency sample times a complete policy call. Independent cross-policy audits and game-state copying happen outside that timer. The order of ranked proposals rotates by board and seat. The v5 control was collected separately. Wall-clock timing varies with CPU load and cached state.

## Record formats

Each panel has a gzipped JSON Lines file with one row per board-seat and a JSON summary. The row includes every arm's winner, focal win, terminal action-history digest, number of turns, focal proposal latencies and offers. For each proposal it records the recipient, baskets, actual reply, legal kinds before and immediately after acceptance, and ensuing first paid spend within the same turn. Resource vectors are wood, brick, sheep, wheat and ore. Seat numbers start at zero in the data. First differing offers are joined by identical history hashes. The complete actor view, certified public history features and competing offer ranks are saved for all pilot/smoke differences and every 32nd confirmation board on seat zero.

Fallback offers additionally record separate five-class forecast vectors from the terms, history and fixed-prior models. For calibration against simulator behavior, each accepted fallback deal is labeled by the subsequent first road, settlement, city or development purchase that turn, including free roads. An explicit turn end with no such action supplies the fifth class. A terminal same-turn record with no observable subsequent build is censored. Brier score is the sum of squared error across the five probabilities per example. The paid conversion metric excludes free roads. These conditional diagnostics and proposal acceptance rates describe the tested simulator pool. The primary endpoint includes every assigned focal game. [Statistical analysis](summarize.py)
