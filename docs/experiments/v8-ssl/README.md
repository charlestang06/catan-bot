# Self-supervised learning from v8 games

A small neural network learned to forecast each rival's **visible point gain** over one rotation from stock v8 trajectories. Its held-out log loss was 0.4150 versus 0.5428 for a constant probability learned on training boards. Transferring its encoder to the imminent-win forecast gave a small, inconclusive difference from training that same network from scratch. The experiment measures forecasts. Playing strength would require an action-selection experiment.

| Task on 128 test boards | Control | Learned model | Paired change in log loss, 95% board bootstrap interval |
| --- | ---: | ---: | ---: |
| Rival has more visible VP at the next focal end turn | 0.54282 (training frequency) | 0.41503 (self-supervised) | −0.12779 [−0.13934, −0.11600] |
| Which rival wins before v8 gets another turn, or all survive the rotation | 0.09383 (scratch) | 0.09312 (pretrained then fine-tuned) | −0.00071 [−0.00516, +0.00408] |

The [source archive](../v8-strategic-continuations/forecast/end-turns.jsonl.gz) contains 512 distinct board layouts, evenly divided between peer and mixed fields. Sorting by board ID gives 256 training boards, 128 validation boards for selecting an epoch, and 128 test boards. Each snapshot contains 13 player-visible features per rival. The future snapshot supplies only the training target. Terminal windows lack a next focal end turn and are excluded from this first task. The transfer task includes those windows. Each board has equal weight in evaluation. The intervals resample boards for one training seed.

There were 3,869 training, 2,012 validation, and 1,941 test transitions, each yielding three rival labels. The downstream test used 2,069 end turns. Both transfer arms used the same architecture, prediction-head initialization, minibatch order and update budget. The archive's earlier feature-engineered scoring-route model scored 0.0916 on the same downstream test after refitting on 384 development boards.

Run `.venv/bin/python docs/experiments/v8-ssl/train.py` from the repository root. The [checkpoint](forecast.pt) stores feature order, training means and scales, and the state dictionaries for all three fits. Pass standardized features shaped (batch, 3, 13) to the model. For the SSL task apply sigmoid per rival. For imminent wins prepend a zero survival logit and apply softmax over the four outcomes. [Training script](train.py) · [Metrics and source hash](results.json)

## Restore the pilot

The annotated tag `v8-ssl-pilot-v1` pins the checkpoint, training script, metrics and compressed training observations. From a clone, run:

```sh
git fetch origin tag v8-ssl-pilot-v1
git worktree add --detach ../v8-ssl-pilot-v1 v8-ssl-pilot-v1
cd ../v8-ssl-pilot-v1
shasum -a 256 -c docs/experiments/v8-ssl/SHA256SUMS
```

The saved fits used Python 3.13.2, NumPy 2.5.4 and PyTorch 2.15.0 on CPU. The training script sets its seeds, split and thread count. Running it again writes a new checkpoint and metrics to the selected worktree.
