# Repairing the four-player settlement opener

The repaired opener won **19/64** against three stock v8 rivals on the independent confirmation panel. Stock v8 won **17/64** on the same assignments. The learned opener recovered competitive production and won twice by changing v8's placements. Two additional wins leave the advantage over v8 uncertain. The trained opener is available as an opt-in player. [Confirmation games](opening-repair-confirmation.json) · [Trained weights](opening-models/model.pt)

The first learned openers lost all 32 games on the direct v8 panel. Their two settlements averaged 11.1 expected resource cards per 36 rolls with SSL and 15.3 without, against 20.1 for v8. The SSL opener chose a port on every first placement. The model without SSL had zero wheat production on every assignment. Only the two focal settlements varied. [Original comparison](v8-match.json)

The later fixed epoch-180 SSL snapshot won 40/128 games against three v8 rivals, versus 37/128 for the fixed epoch-60 version on the same 32 boards. The snapshot page includes the checkpoint, loading example and paired results. [Epoch-180 snapshot](opening-ssl-180/README.md)

## Comparison against three v8 rivals

Each row covers the same eight new boards played in all four focal seats. Each seat rotation starts a separate game with its own dice stream, so stock can win more or fewer than eight. Production is the expected number of cards from the two settlements over 36 fair rolls, before robber or bank effects. [Game-by-game results](opening-repair-match.json)

| Focal settlement policy | Wins | Mean cards per 36 rolls | Openings without wheat | First settlement at a port |
| --- | ---: | ---: | ---: | ---: |
| Stock v8 | 3/32 | 20.03 | 0/32 | 0/32 |
| Original learned opener with SSL | 0/32 | 11.19 | 28/32 | 32/32 |
| Repaired opener, imitation and production prediction | 6/32 | 20.06 | 0/32 | 0/32 |
| Repaired opener after RL fine-tuning | 5/32 | 20.13 | 0/32 | 0/32 |

The repaired opener gained six wins over the original, an 18.75 percentage point improvement (95% whole-board bootstrap interval +6.25 to +34.38). It gained three wins over stock, all on two boards, and lost none (+9.38 points, interval 0 to +21.88). It made the same two choices as stock on 23/32 assignments. The RL version changed the repaired opening on three assignments and lost one of its wins (+6.25 points against stock, interval 0 to +15.63). [Paired results](opening-repair-match.json)

On the 16 independent confirmation boards, the repaired opener matched both stock placements in **59/64** assignments. Of the five different openings, two turned a stock loss into a focal win and three preserved the focal outcome. That gives a **+3.13 percentage point** difference, with a 95% whole-board bootstrap interval of **0 to +7.81**. Starting production averaged **19.56** expected cards per 36 rolls for the repair and **19.41** for stock. The repair lacked wheat once and stock twice. The confirmation applies to these two settlement decisions against the released v8 lineup, with domestic offers disabled. [All 64 paired outcomes](opening-repair-confirmation.json)

## Effect of self-supervised production prediction

The repaired opener won **33/128 games with the production loss and 33/128 with imitation alone**. Both models trained from the same initialization on the same v8 drafts. The same development selection rule chose epoch 32 with SSL and epoch 40 without. Each model chose only the focal seat's two settlements. Three stock v8 rivals played against it, v8 chose all roads and subsequent actions, and domestic offers were disabled. [Training with SSL](opening-repair-training.json) · [Training with imitation alone](opening-repair-imitation-only.json)

| Board panel | Wins with SSL | Wins with imitation alone | Identical opening pairs | Focal wins gained / lost with SSL |
| --- | ---: | ---: | ---: | ---: |
| [Original confirmation boards](opening-ssl-ablation-confirmation.json) | 19/64 | 18/64 | 60/64 | 1 / 0 |
| [Fresh boards](opening-ssl-ablation-fresh.json) | 14/64 | 15/64 | 61/64 | 0 / 1 |
| Both panels | 33/128 | 33/128 | 121/128 | 1 / 1 |

On the original 16 confirmation boards, the imitation-only model played all four seats using the published chance seeds. Its outcomes were paired with the recorded SSL games. On 16 additional boards (426157000–426157015), both models played every game to completion, with the same chance stream within each board and seat. The win-rate difference with SSL was +1.56 percentage points on the original panel (95% whole-board bootstrap interval 0 to +4.69) and −1.56 on the fresh panel (−4.69 to 0). These comparisons cover one training seed. Stock v8 remains the default for this experiment.

On the fresh boards, we also scored all 5,332 legal sites across 128 settlement decisions made by v8. Adding SSL reduced per-resource forecast RMSE from **3.64 to 0.59** expected cards per 36 rolls, an **83.8% reduction**. Both models matched v8's chosen site on **116/128** decisions. The imitation-only model's forecast head received no direct production training. [Forecast results](opening-ssl-ablation-forecast.json)

The [reproduction commands](#reproduce-from-the-project-root) regenerate the imitation-only checkpoint. To replay a recorded assignment against the pinned v8 player, pass its board and focal seat, the panel seed (20261203), and each loaded model to [`get_game`](../../../tools/seat_graph_opening_match.py). For the forecast comparison, generate the eight v8 choices per fresh board with `teacher_draft` and score each frozen model with [`evaluate`](../../../tools/seat_graph_opening_train.py).

## Training and evaluation protocol

1. Collect v8's two settlement choices in every seat of 128 different snake drafts, using boards 426150000–426150127. Train a policy to rank the **full legal menu** by directly rewarding the demonstrated move. Train an auxiliary head on the expected production of each of the five resources for every legal site, counting both settlements when choosing the second. Gross production uses the public dice numbers before robber or bank effects. Select the checkpoint by v8 choice agreement, then cross-entropy, on 32 separate development boards (426151000–426151031).
2. Freeze this policy. The inference network scores sites using public tile, production, recipe, port and expansion features. The auxiliary production head reads the tiles adjoining each candidate and the player's earlier settlement. The selected v8 move appears only as a training label. [Model](../../../src/colonist_rl/settlement_graph.py) · [Imitation and production training](../../../tools/seat_graph_opening_train.py)
3. Starting from the same checkpoint, train a second policy on **complete-game wins** against three stock v8 players. Use 16 new boards (426153000–426153015), rotating the focal seat. For each board, sample the focal player's two settlements and play a second game with the current policy's greedy choices on the same chance stream. Each sampled action receives the final win reward, with a baseline averaging the greedy game's outcome and the four-player prior of 0.25. Four batches of four pairs each take one gradient step at learning rate 0.001, with unit KL penalty to the frozen imitation policy. The evaluation uses the final fourth update. [RL runner](../../../tools/seat_graph_opening_rl.py)
4. Evaluate stock v8, the original SSL checkpoint, the repaired imitation checkpoint and the RL checkpoint on eight untouched boards (426152000–426152007) in all four seats. Within a board and seat, match dice, deck and steal streams. Every opponent uses stock v8, which also controls all roads and subsequent actions. Domestic offers are disabled. Freeze the candidates before inspecting the held-out outcomes. Report wins, paired differences and whole-board bootstrap intervals. Measure wheat coverage and gross production directly from the two settlements each policy actually chose. [Evaluation runner](../../../tools/seat_graph_opening_match.py)
5. After the eight-board comparison, select the repaired opener before RL for an independent comparison with stock. Freeze both policies, the 16 new boards (426156000–426156015), all four seat rotations, and the same pairing and scoring rules before playing the 128 confirmation games.

These four-player Catanatron experiments use the simulator and stock policy from the published direct benchmark, revision `fba58d6d37d66a40bf34ec8b5e4f0043e68e559c`. Each player chooses from their own observation. The auxiliary target derives from the visible board. Full simulator state supplies game outcomes only after play.

## Learning to rank the sites

The 9,601-parameter model saw 1,024 teacher decisions and all 42,348 entries in their legal menus. On the 256 separate development decisions, its top choice agreed with v8 on 17 at initialization and 233 after training (91.0%). The selected checkpoint came from epoch 32. Per-resource production prediction error fell from 3.31 to 0.61 expected cards per 36 rolls (RMSE). These are measurements on v8's decision positions. The full-game comparison uses the openings each player actually chooses. The repair changes the model inputs, action supervision, data volume and auxiliary target together. [Training receipt](opening-repair-training.json)

With the production loss weight set to zero, imitation alone matched v8 on **237/256 (92.6%)** development decisions, compared with **233/256 (91.0%)** with SSL. The runs used the same initialization, public features, drafts, optimizer and selection rule. The gross production of their choices on those teacher positions was 15.12 and 15.14 expected cards per 36 rolls respectively, versus 15.15 for v8. The production loss improved the forecast head's per-resource RMSE from 3.61 to 0.61. Direct imitation with public opening features already recovered v8's placement preferences on these boards. [Imitation-only results](opening-repair-imitation-only.json) · [Imitation with SSL](opening-repair-training.json)

During reinforcement learning, the sampled and greedy policies chose different opening pairs on only 2 of the 16 training boards. The sampled policy won 5/16 and the greedy baseline won 6/16. Only one of the two changed openings changed whether the focal player won. This left few examples from which to learn that a different opening wins. [RL training games and updates](opening-repair-rl.json)

## Confirming a search override

The original search sometimes replaced v8's settlement after just two simulated futures. The optional `--confirm-worlds 4` check compares the proposed override with v8 on four more independent futures, giving both choices the same randomness. The override needs at least two more focal wins than v8 to proceed.

We selected four original overrides on different boards by their recorded identifiers, before running the new futures. Three passed confirmation. On four separate evaluation futures per position, original search won 7/16, confirmed search won 7/16 and stock won 2/16. The single vetoed override tied the stock move at 1/4 in evaluation. These numbers describe previously disputed positions. The check filtered one weak override and added zero wins on this sample. [Paired confirmation results](opening-search-confirmation.json)

## Use the trained opener

Load the experimental player once per seat per game. Call `player.act(view)` with that seat's observation, using the same interface as `PlannerPolicy`. The model supplies both settlement choices. The planner maintains the game state it needs for its roads and continuation. [Player implementation](../../../src/colonist_rl/planner/learned_settlement.py)

```python
import json
from pathlib import Path
from colonist_rl.planner.learned_settlement import SettlementOpeningPlanner

experiment = Path("docs/experiments/hexn-reproduction")
receipt = json.loads((experiment / "opening-repair-training.json").read_text())
player = SettlementOpeningPlanner.from_checkpoint(
    experiment / "opening-models" / "model.pt",
    expected_weights_sha256=receipt["model_weights_sha256"],
)
```

The reinforcement-learned version uses `opening-repair-rl.json` with `opening-models/rl.pt` in the same example. [Imitation and production checkpoint](opening-models/model.pt) · [RL checkpoint](opening-models/rl.pt)

## Reproduce from the project root

To replay the independent comparison against the exact released v8, use the shipped weights and the recorded runtime. This creates a temporary checkout and writes a new result there.

```sh
project="$PWD"
replay=$(mktemp -d)
git archive fba58d6d37d66a40bf34ec8b5e4f0043e68e559c | tar -x -C "$replay"
cp src/colonist_rl/settlement_graph.py "$replay/src/colonist_rl/"
cp tools/seat_graph_opening_match.py tools/seat_graph_opening_confirm.py "$replay/tools/"
mkdir -p "$replay/runs/hexn-reproduction/opening-repair"
cp docs/experiments/hexn-reproduction/opening-models/model.pt \
  "$replay/runs/hexn-reproduction/opening-repair/"
(
  cd "$replay" && PYTHONHASHSEED=0 PYTHONPATH=src "$project/.venv/bin/python" \
    -m tools.seat_graph_opening_confirm --workers 4 \
    --reports "$project/docs/experiments/hexn-reproduction" --output confirmation.json
)
```

To train new weights and run both comparisons against the planner in the current checkout, run the following after generating the original SSL checkpoint. [Original training commands](README.md#run-from-the-project-root)

```sh
export PYTHONHASHSEED=0
export PYTHONPATH=src
reports=runs/hexn-reproduction/opening-repair-reports
weights=runs/hexn-reproduction/opening-repair
mkdir -p "$reports"
for input in seat-graph-pilot v8-match four-player; do
  cp "docs/experiments/hexn-reproduction/$input.json" "$reports/"
done
.venv/bin/python -m tools.seat_graph_opening_train --workers 4 \
  --checkpoint "$weights/model.pt" --output "$reports/opening-repair-training.json"
.venv/bin/python -m tools.seat_graph_opening_train --workers 4 --ssl-weight 0 \
  --checkpoint runs/hexn-reproduction/opening-repair-ablation/imitation-only.pt \
  --output "$reports/opening-repair-imitation-only.json"
.venv/bin/python -m tools.seat_graph_opening_rl --workers 4 \
  --training-report "$reports/opening-repair-training.json" --warmstart "$weights/model.pt" \
  --checkpoint "$weights/rl.pt" --output "$reports/opening-repair-rl.json"
.venv/bin/python -m tools.seat_graph_opening_match --workers 4 --reports "$reports" \
  --output "$reports/opening-repair-match.json"
.venv/bin/python -m tools.seat_graph_opening_confirm --workers 4 --reports "$reports" \
  --output "$reports/opening-repair-confirmation.json"
.venv/bin/python -m tools.hexn_search_confirmation --workers 3 \
  --output "$reports/opening-search-confirmation.json"
```

The direct match reads the original SSL checkpoint at `runs/hexn-reproduction/seat-graph-pilot/ssl_on.pt`. The two-arm confirmation loads only the repaired checkpoint.
