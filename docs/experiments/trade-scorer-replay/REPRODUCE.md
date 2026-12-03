# Reproduce the trade scorer comparison

Run from the repository root with Python 3.11+ and uv. The historical choices, published coefficients, sealed board specifications and raw paired simulation cases are committed. The corrected engine is pinned in the project lock. The frozen v5 source archive is the working version evaluated in the preceding tournament study. Its SHA-256 is `9576433c7dd66c5122f2b3743b17f2ed6acef60e51b0c140a4f9ddb707bfa7bc`. The runner checks the source tree, engine revision and model files.

```sh
uv sync --locked --extra dev
study=docs/experiments/trade-scorer-replay
frozen=runs/second-tournament-replay/policy
mkdir -p "$frozen"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$frozen"
export PYTHONPATH="$PWD/$frozen/src:$PWD/$study"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1

.venv/bin/python -m unittest discover -s "$study" -p 'test_*.py'
.venv/bin/python "$study/verify_corpus.py"
.venv/bin/python "$study/verify_gameplay.py" --receipt runs/trade-gameplay-verification.json
```

The last command reconstructs every summary from stored cases, regenerates all public boards, and reruns the four excluded smoke seats and all four seats of the first confirmation board. The durable checks compare decisions, trajectories and winners. Wall-clock latency varies by machine.

To play the entire main trial again, run the following in a fresh working directory containing the checkout and environment above. On an interrupted run, each panel resumes from its validated board-seat checkpoints under `runs/trade-scorer-replay/`. Results and latency samples are written to the study's `gameplay/` directory.

```sh
.venv/bin/python "$study/freeze_boards.py"
.venv/bin/python "$study/gameplay.py" smoke --workers 4
.venv/bin/python "$study/gameplay.py" screen --workers 4
.venv/bin/python "$study/gameplay.py" confirmation --workers 4
```

The optional trade policies expose the same `propose(view)` and `act(view)` interfaces as the frozen planner. Use its ordinary turn driver to offer once at the first eligible post-roll opportunity, resolve the recipient's legal response, and then call `act` on the resulting view. The [paired runner](gameplay.py) exercises this path through terminal games. For example, with the environment above:

```python
from learned_trade import make_policy
from road_trade import RoadTradePolicy

learned = make_policy()
road = RoadTradePolicy()
```

To refit or regenerate the historical experiments, use the [conditional trade fit](LEARNED-CHOICE.md), [direct proposal and response evaluation](HUMAN-OFFERS.md) and [spending model instructions](SPENDING.md). To reconstruct the historical actor views from the two publisher downloads, use the commands in the [STAC decision dataset card](../../../datasets/stac-decisions-v1/README.md).

The separate [championship spending forecast](tournament-spending/README.md) fits directly to the committed public event archive, with 70 development boards and 35 evaluation boards.

The [isolated price and partner comparison](price-ablation/REPRODUCE.md) uses a separate block of 32 boards. Its verifier re-scores both candidates on the same saved actor observation at the first different offer and can replay a complete matched pair.

## Verification on a clean export

All 11 scorer tests passed using only committed files and the frozen environment. The corpus verifier joined all 2,962 observations and labels, and the primary gameplay verifier reproduced all summaries and 24 rerun games. The separate ranking verifier checked all 128 evaluation assignments. Refitting the championship spending model regenerated the committed parameters and summary byte for byte.

The broader project suite on the locked packages reported 2,146 passed, two skipped and seven failures in an isolated temporary environment. The engine-identity test requires a virtual environment named `.venv` and passed in the project environment. The remaining six failures also reproduced in a clean checkout of the pre-study revision `3d66139e` using its own locked `.venv`. One native-opponent test pins the older upstream player-file hash, and five public-fact replay tests expect the older Catanatron revision. The experiment runner independently verifies the corrected engine revision and its frozen opponent policies.
