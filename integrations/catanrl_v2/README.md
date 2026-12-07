# catanrl-v2 four-player release

The upstream `openhex-4p-v2.4` tag pins the four-player greedy policy
`POLICY:ckpt=ppo-4p/main@e3650#813b2c61338f`. The preparation script verifies
the release commit, both inference submodules, and the release archive
digest before loading the checkpoint in an isolated Python 3.11 runtime.
[Upstream release](https://github.com/mcrco/catanrl-v2/releases/tag/openhex-4p-v2.4)

```sh
integrations/catanrl_v2/prepare.sh runs/catan-and-ai-upstream/catanrl-v2
```

The smoke invokes the upstream `ViewAgent` in strict mode on an upstream
four-player fixture and checks that the policy selects a legal opening.
A match in the Colonist RL evaluator still needs a seat-view and action
bridge for our board, domestic market, and public event stream.

The strict smoke passed on the local Mac. The [decision worker](worker.py)
also returned a valid menu index for the initial settlement on Colonist RL
board 986120605. It reads a seat view and its legal menu as one JSON line
per decision and returns the selected menu index. The evaluator-side
projection must redact hidden cards and dice state and validate post-opening
phase and event mapping before full games are scored.

The local seat projection and persistent worker completed a four-copy
self-play game on board 986120605 in 220 referee steps. The fork rebuilt
some positions from the seat snapshot after atomic discards interrupted
its event replay. Strict action validation stayed enabled. This checkpoint
plays without an upstream trade judge, so it declines domestic offers.

The Compact256 research experiment uses board 986120606 and rotates both
V11 and V12 through the four seats against three copies of the release.
Apply the [runtime patch](../../docs/experiments/catan-and-ai/compact256-catanrl-v2-runtime.patch)
after the two earlier overlay patches and copy the
`src/colonist_rl/adapters/catanrl_v2.py` module into that runtime.
Set `COLONIST_CATANRL_V2_HOME` to the prepared checkout and
`COLONIST_CATANRL_V2_WORKER` to the absolute path of this directory's
`worker.py`. Use the [frozen manifest](../../docs/experiments/catan-and-ai/compact256-vs-catanrl-v2.json).

The main checkout also registers `catanrl-v2-4p` as a shared research
opponent. A separate four-seat local smoke against the heuristic focal
policy resolved every game on board 986120607. The upstream bot won all
four games. The V12 results use the Compact256 research runtime above.

## Current V12 release referee

The main evaluator accepts `catanrl-v2-4p` in a research manifest's
`opponent_lineup`. The [release development manifest](../../docs/experiments/catan-and-ai/release-v12-mixed-development.json)
seats it with TSVRN9 v89w and Catanatron Weighted Random. Both focal arms
use the public counteroffer table. The older Compact256 overlays remain
available to reproduce the frozen historical runs.

Starting at the repository root, prepare both upstream checkpoints
and the local Compact256 package, then run the shared evaluator.

```sh
export COLONIST_CATANRL_V2_HOME="/path/to/prepared/catanrl-v2"
export COLONIST_CATANRL_V2_WORKER="$PWD/integrations/catanrl_v2/worker.py"
export COLONIST_V89W_HOME="/path/to/prepared/tsvrn9-upstream"
export COLONIST_COMPACT256_PACKAGE="/path/to/verified/compact256-package"
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python -m colonist_rl.v9_research \
  --manifest docs/experiments/catan-and-ai/release-v12-mixed-development.json \
  --output runs/catan-ai-release-development --cache runs/research-cache --workers 1
```

[TSVRN9 worker setup](../v89w/README.md) · [V12 package setup](../../website/v12.md)
