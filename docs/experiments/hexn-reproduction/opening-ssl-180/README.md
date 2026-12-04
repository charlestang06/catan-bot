# Fixed epoch-180 SSL settlement opener

This snapshot chooses the focal player's two starting settlements in four-player Catan. The v8 planner handles the opening roads and all later decisions. Use the **fixed epoch-180 weights** to try the experimental player. The checkpoint selected by agreement with v8 was epoch 32. The training record identifies the snapshot under `final`. [Snapshot weights](../opening-models/ssl-epoch-180.pt) · [Training record](long-ssl-training.json)

## Load the snapshot

Run from the project root with the project Python environment. Create one planner per seat per game and pass that player's public observation to `player.act(view)`. [Player interface](../../../../src/colonist_rl/planner/learned_settlement.py)

```python
import json
from hashlib import sha256
from pathlib import Path

from colonist_rl.planner.learned_settlement import SettlementOpeningPlanner

experiment = Path("docs/experiments/hexn-reproduction")
weights = experiment / "opening-models" / "ssl-epoch-180.pt"
record = experiment / "opening-ssl-180" / "long-ssl-training.json"
snapshot = json.loads(record.read_text())["final"]

assert snapshot["epoch"] == 180
assert sha256(weights.read_bytes()).hexdigest() == snapshot["checkpoint_sha256"]
player = SettlementOpeningPlanner.from_checkpoint(
    weights, expected_weights_sha256=snapshot["model_weights_sha256"]
)
```

## Paired results

Each policy played the focal seat against three frozen v8 rivals on 32 boards, with four seat rotations per board. The panels matched chance streams within each board and seat and disabled domestic offers. Each policy drafted its own opening. Games with identical complete setup histories on the same board, seat and chance seed shared the v8 continuation. Separate terminal replays checked that reuse. [First panel](gameplay.json) · [Independent replication](replication.json) · [Replay checks](gameplay-replay-check.json) · [Replication audit](replication-audit.json)

| Focal settlement policy | First 64 | Next 64 | Total wins | Production forecast RMSE |
| --- | ---: | ---: | ---: | ---: |
| SSL at epoch 180 | 17 | 23 | **40/128** | 0.273 |
| SSL at epoch 60 | 15 | 22 | 37/128 | 0.424 |
| Imitation alone at epoch 180 | 15 | 21 | 36/128 | 3.554 |
| Earlier SSL opener selected at epoch 32 | 15 | 21 | 36/128 | 0.615 |
| Extra-board SSL pretraining plus the original fit | 15 | 21 | 36/128 | 0.104 |
| Stock v8 | 12 | 22 | 34/128 | — |

Extending training from epoch 60 to 180 gained four focal wins and lost one. The paired difference was **+2.34 percentage points**, with a 95% whole-board bootstrap interval of **−0.78 to +5.47**. Both models chose the same settlement pair in 119/128 assignments. The forecast RMSE is measured on 10,591 legal sites, in expected gross cards per resource per 36 rolls. These results cover one training seed and one opponent lineup. The snapshot is available as an opt-in for further testing. [Combined results](combined.json) · [First forecast panel](heldout-forecast.json) · [Replication forecast panel](replication-forecast.json)

## Regenerate the checkpoint

Training used 128 boards for fitting and 32 for development. The runner checks the original 60-epoch training prefix against the published SSL record, keeps the optimizer state and minibatch sequence, and continues at a learning rate of 0.0003 through epoch 180. The files preserve the original run paths and hashes. [Original training record](../opening-repair-training.json) · [Fixed epoch-60 controls](prefix-finals.json) · [Imitation control](long-off-training.json) · [Extra-board control](pretrained-ssl-training.json)

Run the following from the project root using the Python, PyTorch and simulator versions recorded in the training record. It rebuilds the training menus and checkpoint in a temporary copy of the benchmark revision.

```sh
project="$PWD"
scratch=$(mktemp -d)
experiment=docs/experiments/hexn-reproduction
run=runs/hexn-reproduction/opening-ssl-longer
git archive fba58d6d37d66a40bf34ec8b5e4f0043e68e559c | tar -x -C "$scratch"
mkdir -p "$scratch/$run" "$scratch/$experiment"
cp src/colonist_rl/settlement_graph.py "$scratch/src/colonist_rl/"
cp tools/seat_graph_opening_train.py "$scratch/tools/"
cp "$experiment/opening-repair-training.json" "$scratch/$experiment/"
cp "$experiment/opening-ssl-180/collect_original_menus.py" \
   "$experiment/opening-ssl-180/continue_training.py" "$scratch/$run/"
(
    cd "$scratch" || exit 1
    export PYTHONHASHSEED=0 PYTHONPATH="$PWD/src:$PWD"
    "$project/.venv/bin/python" "$run/collect_original_menus.py" &&
    "$project/.venv/bin/python" "$run/continue_training.py" ssl
)
```

The regenerated snapshot is `$scratch/$run/long-ssl-final.pt`. Its tensor SHA-256 in the recorded environment is `a49cf061b72bfb8b6c38addda1876603c018d1275722a4557cb6d46e3d9c319a`. [Menu collector](collect_original_menus.py) · [Training runner](continue_training.py)
