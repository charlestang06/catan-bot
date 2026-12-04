# Reproducing HexN

We verified HexN's published two-player results, trained fresh networks with the author's PPO code and ran paired-rollout search on the resulting checkpoints. We also tested opening search on this project's four-player v8 planner and built a separate four-player policy with an action-conditioned resource forecast. [Research paper](https://hexn.brsm.dev/papers/StMarie2026-TwoPlayerCatan.pdf) · [Archived games](https://doi.org/10.57967/hf/11587) · [Four-player architecture and training plan](ARCHITECTURE.md)

For the repaired four-player opener, the trained weights, and its comparison with the original checkpoints, see the [settlement training and evaluation report](OPENING-REPAIR.md).

## Against three stock v8 opponents

Keep stock v8 for starting settlements. We tested four opening policies on the same eight fresh boards, rotating the focal player through all four seats. Each policy chose only its two starting settlements. V8 chose every road and every later move, and domestic offers were disabled. The two evaluation runners agreed on all 32 stock winners and all 64 stock settlement placements. [Comparison protocol](PROTOCOL.md)

| Focal opening policy | Wins | Wins gained / lost vs stock | Win-rate difference, paired 95% interval |
| --- | ---: | ---: | --- |
| Stock v8 | 9/32 (28.1%) | — | Reference |
| V8 with paired opening search | 9/32 (28.1%) | 2 / 2 | 0.0 percentage points [−15.6, +12.5] |
| Learned opener with SSL | 0/32 | 0 / 9 | −28.1 percentage points [−43.8, −12.5] |
| Learned opener without SSL | 0/32 | 0 / 9 | −28.1 percentage points [−43.8, −12.5] |

Search changed 12 of 64 settlement choices and used 256 additional games to evaluate candidates. It tied stock on this panel. Both frozen neural checkpoints underperformed stock. Intervals resample entire boards. [Search decisions and outcomes](search-v8-match.json) · [Learned-policy decisions and outcomes](v8-match.json)

## Published results

| Comparison | Reproduced result | Evidence |
| --- | --- | --- |
| HexN-Ensemble on the ranked human ladder | 67 wins in 100 games. The 95% Wilson interval is 57.3% to 75.4%. | [Game audit](archive-audit.json) |
| Opening search against the same network playing greedily | Search won 1,115/2,000 seat-swapped games (55.75%). This recovers the paper's 5.8-point gain over an even matchup. The paper reports that setup used about 2% of full search's CPU time. | [Game counts](archive-audit.json) · [Figure 3 and timing](https://hexn.brsm.dev/papers/StMarie2026-TwoPlayerCatan.pdf) |
| Opening search against catanrl | 2,600/4,000 wins with search and 2,422/4,000 without. The paired gain was 4.45 percentage points, with a 95% interval of 2.78 to 6.12. | [Figure 3 comparisons](archive-audit.json) |
| Full search against an earlier network | A gain of 5.20 percentage points, with a paired 95% interval of 2.65 to 7.75 across 1,000 boards. | [Figure 3 comparisons](archive-audit.json) |

The archive has 116,000 agent-game records in 32 comparisons. The audit verifies each download, reconciles embedded winners with summary rows, and checks board identity and seat rotation before pairing the two arms. In the opening comparison, search reversed 677 losses and 499 wins. The uncertainty calculation treats each seat-swapped board as one observation. [Source revision, hashes and data license](archive-source.json)

We also replayed all 23,193 recorded actions from the 100 human games using the public HexSet 1.33.0 release from the paper's date. Of these games, 71 finished on the board and 29 ended with an award. The same engine replayed all 32 games in a fixed sample of the opening-search comparison. HexSet 1.43.0 replayed all 100 human games and 31 of the 32 sampled agent games. The later friendly-robber rule protects the mover's own buildings and rejects one recorded robber move. The dataset does not identify the exact generating commit. [Paper-date replay](archive-paper-engine-replay.json) · [Later replay](archive-replay.json) · [Rule change](https://github.com/0xBrsm/HexSet/blob/fdea7029cb8484dfb882a385138083b215d8ecaa/CHANGELOG.md#1370)

## Fresh two-player training and search

The independent training runs start HexN-Zero from random weights and use its 267,008-parameter graph network. The two-player rules require 15 points, use balanced dice, set the discard threshold at nine and enable friendly robber. Both seats learn from their own decisions. The training guide gives the source pins, PPO settings and commands for scaling the experiment. [Training guide](UPSTREAM.md)

| Source versions | Updates | Self-play games | Training positions | Reached 15 points | Hit the 300-turn limit |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Paper-date release](upstream-paper-smoke.json) | 2 | 16 | 11,732 | 5 | 11 |
| [Later release](upstream-smoke.json) | 2 | 16 | 11,647 | 5 | 11 |
| [Later release](upstream-pilot.json) | 8 | 64 | 44,356 | 33 | 31 |

The 64-game run includes the later release's first 16 games. Two independent launches of the later two-update configuration produced identical game records and model tensors. Strict replay recovered every action and outcome in both the paper-date run and the 64-game run. [Training guide and verification](UPSTREAM.md)

We compared each checkpoint playing greedily with the same weights using the paper's opening search budget of 64 worlds, up to six candidates and eight turns of lookahead. With the paper-date release, which considers compound setup moves, greedy won one game and the other hit the turn limit. With the later release, which can evaluate one move at a time, both games on the same board hit the limit. Each checkpoint occupied both seats. A separate full-game search check at two worlds, two candidates and one turn exercised 652 decisions on another seat-swapped board. Both games also hit the limit. [Paper-date duel](paper-duel.json) · [Later two-update duel](upstream-duel.json) · [Full-game search check](full-search-smoke.json)

The eight-update checkpoint played four additional boards in both seats. Opening search won once, greedy won zero and seven games hit the turn limit. The winning game ended 15–6 on turn 264. Those seven unresolved games make this too small a sample to estimate the benefit of search on the new weights. [Eight-update duel](pilot-duel.json)

The paper's strongest player combined two parent policies through distillation and further training. The author did not release its trained weights, its original human training corpus or the Rehex benchmark bot. The Zero run alone used 800 iterations, with a changing batch size and a learning-rate schedule driven by matches against Rehex. The local training runs use small fixed batches. [Paper, Methods and Data and code](https://hexn.brsm.dev/papers/StMarie2026-TwoPlayerCatan.pdf)

## Four-player opening search

Against three heuristic opponents, the searched v8 planner won **16/32** games and stock v8 won **13/32** on the same eight boards and four seats. Search gained seven wins and lost four. The board-paired difference was **+9.38 percentage points**, with a 95% bootstrap interval from **−15.63 to +34.38**. The interval includes both a substantial loss and a substantial gain. [Full games and paired outcomes](four-player.json)

Search changed 21 of 64 focal settlement placements. Each decision compared v8's site with one alternative on two shared planning worlds, for 256 simulated games played to a winner. A second run reproduced every placement, sampled outcome and game trace. The actual evaluation used separate dice, development-card and steal streams. The opening roads and subsequent turns used the usual policies. Domestic offers were disabled and bank and port trades were enabled. This experiment uses four seats, standard dice, a ten-point target and terminal rollout wins. [Protocol](PROTOCOL.md) · [Runner](../../../tools/hexn_openings.py)

## Four-player SSL/RL prototype

We trained a new four-seat graph policy to choose starting settlements using only the acting seat's view. It scores each legal location, predicts who will win, and can learn an auxiliary task of predicting the actor's resources after setup. Two models with identical starting weights each trained on four self-play games after six pretraining games. On two fresh boards rotated through all four seats against three stock v8 opponents, the SSL model won **0/8**, the same model trained without SSL won **0/8**, and the stock v8 focal player won **1/8**. V8 controlled roads and all subsequent turns. Neither learned opening improved on v8 in this pilot. [Architecture and larger comparison plan](ARCHITECTURE.md) · [Held-out results and checkpoint hashes](seat-graph-pilot.json)

## Run from the project root

The archive recount requires the `zstd` executable. Training requires the project Python environment and a C++17 compiler. Downloaded data and generated checkpoints live under `runs/hexn-reproduction/`. [Pinned environment](../../../uv.lock)

```sh
uv sync --extra dev
out=runs/hexn-reproduction
.venv/bin/python -m tools.hexn_audit --fetch --cache "$out/archive" --output "$out/recount.json"
.venv/bin/python -m tools.hexn_upstream --profile paper --fetch
.venv/bin/python -m tools.hexn_archive_replay --paper-engine "$out/paper-upstream/HexSet" \
  --cache "$out/archive" --output "$out/paper-replay.json"
.venv/bin/python -m tools.hexn_duel --profile paper --checkpoint "$out/paper-zero/iter-00002.pt" \
  --resume --journal "$out/paper-setup.games.jsonl" --output "$out/paper-duel.json"
PYTHONHASHSEED=0 PYTHONPATH=src .venv/bin/python -m tools.hexn_openings \
  --first-board 426120000 --boards 8 --worlds 2 --candidates 2 --workers 4 \
  --output "$out/four-player.json"
PYTHONHASHSEED=0 PYTHONPATH=src .venv/bin/python -m tools.seat_graph_study \
  --checkpoint-dir "$out/seat-graph-pilot" --output "$out/seat-graph-pilot.json"
PYTHONHASHSEED=0 PYTHONPATH=src .venv/bin/python -m tools.seat_graph_match \
  --base 426133000 --boards 8 --workers 4 --output "$out/v8-match.json"
PYTHONHASHSEED=0 PYTHONPATH=src .venv/bin/python -m tools.hexn_openings \
  --table v8 --first-board 426133000 --boards 8 --worlds 2 --candidates 2 --workers 4 \
  --output "$out/search-v8-match.json"
```

Omitting `--fetch` reuses downloaded inputs offline. For full-game two-player search, pass `--search full` and choose a new journal. Each journal stores every played action and the outcomes for the candidate moves across sampled worlds. The compact report records each seat's score and whether it reached the victory target.
