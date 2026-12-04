# Self-supervised forecasting and playing strength in v8

On 256 fresh boards the expanded forecast reduced point-gain log loss by **16.1%** and imminent-win log loss by **10.4%** against the frozen pilot. The selected robber policy won **248 of 768 matched games**, five more than stock v8. The estimated playing-strength difference was **+0.65 percentage points** with a 95% paired interval of **−2.34 to +3.65**. This supports keeping the forecast checkpoint and leaves a playing-strength gain unconfirmed.

## Forecast accuracy

Across 2,560 distinct stock-v8 layouts, the collector recorded 41,204 end turns. The 1,920 training layouts contributed 28,915 nonterminal transitions and **86,745 rival point-gain labels**, up from 11,607 in the pilot. The 256 validation boards selected epochs. Testing used the original 128-board holdout and 256 new layouts. Half the games used three v8 opponents. Half used v8, a port specialist and an ore/wheat/sheep specialist. Lower log loss is better. The intervals resample whole boards and refer to expanded minus pilot loss. [Compressed game observations](games.jsonl.gz) · [Saved weights](expanded.pt) · [All controls and intervals](results.json)

| Holdout | Forecast | Frozen pilot | Expanded | Relative reduction | Paired difference, 95% interval |
|---|---|---:|---:|---:|---:|
| Original 128 | Rival gains visible points | 0.41503 | **0.34403** | 17.1% | −0.07100 [−0.08098, −0.06073] |
| Fresh 256 | Rival gains visible points | 0.41767 | **0.35035** | 16.1% | −0.06732 [−0.07449, −0.05988] |
| Original 128 | Imminent rival victory | 0.09312 | **0.08451** | 9.2% | −0.00860 [−0.01629, −0.00106] |
| Fresh 256 | Imminent rival victory | 0.09382 | **0.08402** | 10.4% | −0.00979 [−0.01720, −0.00297] |

The point-gain controls show where the improvement came from. Refitting the pilot on 1,920 layouts scored 0.41453 on fresh boards. The expanded model trained on the original 256 layouts scored 0.37250. Increasing its training set to 1,920 with the **same seed** brought that to 0.35610, a paired change of −0.01641 [−0.02002, −0.01271]. Averaging the three trained seeds brought it to 0.35035.

For imminent victory, the larger 13-input refit already scored 0.08444. The expanded scratch and pretrained ensembles scored 0.08419 and 0.08402. Their difference was −0.00017 [−0.00192, +0.00161]. Limiting both to 64 terminal-labeled training boards gave 0.10167 from scratch and 0.10221 with pretraining. Both comparisons leave the contribution of pretraining to this task uncertain. At eight visible rival points the model forecast a 16.8% imminent win rate and observed 58/325 (17.8%). At nine or more it forecast 35.6% and observed 41/127 (32.3%). [Full calibration and label-budget results](results.json)

## Playing strength

On the 64 selection boards, stock won 24 games. The forecast-weighted robber won 23. Adding the cautious or active second-settlement rule gave 21 and 20 wins, respectively. The prespecified selection rule advanced the robber policy alone. All other decisions and all three opponents used their original implementations. [Selection results and source freeze](selection.json) · [Selection game records](screen-games.jsonl.gz)

| Matched panel | Boards | Stock wins | Forecast-policy wins | Gained / lost | Change in win rate, 95% paired interval |
|---|---:|---:|---:|---:|---:|
| Fresh forecast holdout | 256 | 87 | 90 | 29 / 26 | +1.17 pp [−4.30, +6.64] |
| Independent gameplay-only replication | 512 | 156 | 158 | 45 / 43 | +0.39 pp [−3.13, +3.91] |
| **Combined** | **768** | **243** | **248** | **74 / 69** | **+0.65 pp [−2.34, +3.65]** |
| Against three stock v8 opponents | 384 | 96 | 94 | 32 / 34 | −0.52 pp [−4.69, +3.65] |
| Against v8 and two specialists | 384 | 147 | 154 | 42 / 35 | +1.82 pp [−2.60, +6.25] |

The last two rows partition the combined panel by opponent lineup. Estimates pair the focal player on the same layout and chance tape and resample whole boards within each lineup and seat. The robber policy changed 1,192 decisions in 582 games. The winner changed on 226 layouts. In 83 of those, the intervention changed which opponent won. The focal player gained 74 wins and lost 69. [Tournament results](tournament.json) · [256-board journal](confirmation-games.jsonl.gz) · [512-board journal](replication-games.jsonl.gz)

A post-hoc diagnostic separates identifying a potential winner from pricing a robber move. In the 169 fresh end-turn windows followed by a rival victory, the expanded win head gave the actual winner the highest probability **154 times**. The pilot did so 149 times. The deployed mixture of point gain and win risk gave that rival top weight 140 times. The stock points-and-cards threat term earned 133.5 first-place credits with ties split. These rankings use the end-turn observations. Actual robber decisions also depend on legal tiles, self-blocking and the value of the stolen card. [Diagnostic calculation](audit.py)

## What the agent learns

At the end of a v8 turn, the main forecast estimates the chance that each rival will have more visible victory points by the next v8 end turn. The same network learns seven other changes from successive observations, including city upgrades, additional buildings, development-card count increases and award changes. Only windows with a subsequent observation supply these labels. A second head uses terminal labels to estimate whether v8 survives the next rotation or which of the three rivals wins first. [Training and evaluation](train.py)

The focal player can see resource production, spending, trades and robber events. Its ledger maintains bounds on rival hands. The inputs include those bounds through hand expectations, variances and estimated ability to pay each recipe, along with geometry, ports, public holdings and changes over the past two rotations. The actual rival hands and future die rolls stay inside the simulator. The point-gain head starts from public access to a scoring build or the largest army. The win head starts from a public estimate of immediate scoring routes and learns a correction to its log odds. Both the pretrained and scratch models receive that same starting estimate. Each of three networks shares an encoder across the rival seats and pools their representations to capture competition at the table. [Observation builder](capture.py)

For robber decisions, the policy weights production denial and the value of stealing by predicted point gain and imminent-win risk using the current public position and the two preceding focal end turns. The forecast was trained at end turns, so its use at a robber prompt is evaluated in full games. The two opening candidates also use a ridge model trained on second-settlement choices made by stock v8 in the training games. It predicts a weighted sum of visible points, production and held development cards over three future snapshots. Their thresholds for changing the stock choice are 0.35 and 0.12 forecast units. Only observed stock placements have training labels. The paired matches test what happens when the agent actually plays the alternatives. [Opening forecast](opening.py) · [Decision policy](policy.py)

## Reproduce

The simulator was pinned to `0670d428ce8de0f303349b724e52aa0ea5d1b56b`. The study compares forecasts by resampling whole boards. The playing-strength comparison matches the board, focal seat, opponent lineup, shuffled deck, turn-indexed dice and steal seeds. Stock results come from the captured games. The tournament saves each selected action and the complete action-trace digest. [Study protocol](PROTOCOL.md) · [Tournament](tournament.py)

The archived run used Python 3.13.2, NumPy 2.5.4 and PyTorch 2.15.0 on CPU. From the repository root, verify the snapshot hashes and rescore the saved checkpoint with the locked Python environment.

```sh
shasum -a 256 -c docs/experiments/v8-ssl-scale/SHA256SUMS
.venv/bin/python docs/experiments/v8-ssl-scale/train.py --verify
.venv/bin/python docs/experiments/v8-ssl-scale/audit.py
```

To verify the tournament with the exact stock implementation, make a temporary checkout from the repository root. The verifier rescores all 768 pairs and replays four full game traces.

```sh
study=docs/experiments/v8-ssl-scale
work=$(mktemp -d)
py="$PWD/.venv/bin/python"
export GIT_DIR=$(git rev-parse --absolute-git-dir)
git archive 0670d428ce8de0f303349b724e52aa0ea5d1b56b src tools docs/experiments pyproject.toml uv.lock | tar -x -C "$work"
mkdir -p "$work/$study"
cp "$study"/*.py "$study"/*.pt "$study"/*.json "$study"/*.gz "$study/PROTOCOL.md" "$work/$study/"
cd "$work"
export PYTHONPATH=src:. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
"$py" "$study/tournament.py" --verify
```

To regenerate every game and refit the weights in the same temporary checkout, run the following. Completed game shards can be resumed.

```sh
"$py" "$study/capture.py" games --workers 7
"$py" "$study/opening.py" capture setups.jsonl.gz --workers 2
"$py" "$study/controls.py" replication-controls --workers 3
"$py" "$study/train.py" --pack games
"$py" "$study/opening.py" fit setups.jsonl.gz
"$py" "$study/tournament.py" tournament --workers 7
"$py" "$study/tournament.py" --verify
```
