# Learning when a contested settlement is worth the cards

This experiment compares production V9 at commit `b4551f7e` with a challenger trained on the outcome of buying a settlement versus spending the hand another way. Both used that release's economic, robber and discard policies and the production multi-offer market. The previous 384-game comparison tested a policy that estimated whether a rival could deny the settlement. The value-based discard default was merged after the baseline was frozen. [Previous comparison](../v9-default-contest-comparison/README.md) · [Frozen protocol](PROTOCOL.md) · [Subsequent discard release](../v9-discards/confirmation/README.md)

## Confirmation results

Production V9 and the trained challenger each won **38 of 128 matched assignments** on 32 untouched boards. The challenger gained one win and lost one. Its paired win-rate difference was 0.00 percentage points, with a descriptive 95% board-bootstrap interval of −2.34 to +2.34 points. All 256 games resolved. The challenger missed the frozen promotion criteria and stays experimental. [Paired results](results.json) · [Verified game records](confirmation-game-receipts.zip)

| Opponents | Paired assignments | Production wins | Challenger wins | Paired win difference (95% interval), percentage points |
| --- | ---: | ---: | ---: | ---: |
| Human tournament proxy and two V9s | 64 | 22 | 21 | −1.56 (−4.69 to 0.00) |
| Three V9s | 64 | 16 | 17 | +1.56 (0.00 to +4.69) |

Both players claimed 67 contested settlements. The challenger changed seven decisions across six games. In the human-proxy game that flipped, it claimed a settlement when production would have ended the turn, and finished on eight points instead of winning with ten. In the all-V9 game it flipped to a win, it replaced road purchases with a settlement and a bank trade and reached ten points instead of nine. These two outcomes moved the comparisons in opposite directions.

Mean decision latency under concurrent runner load was 13.3 ms for production and 17.9 ms for the challenger. The median of game-level p95 latencies was 55.7 and 72.8 ms respectively.

## What the challenger learns

On the development boards, a passive observer records a decision only when a worthwhile site is under threat and V9 can settle immediately or fund it this turn. It captures the engine and all four policies immediately before the purchase. Each alternative starts with the same hands, development deck, previous trades, policy memory and chance stream. V9's public economic search nominates the strongest legal move in each spending category. The incumbent's own choice is always included.

The training label is the change in the acting player's eventual win when it claims the site instead of taking that alternative. The paired lines share two possible futures. Both keep the existing deck in order. The second changes future dice, steals and the order in which opponents answer trade offers. A fitted linear model uses public information available at decision time. It can claim the site or give it up for the better alternative. The prespecified switching margin is 4.5 percentage points. [Fit and development diagnostics](fit.json) · [Paired actions and terminal outcomes](fork-outcomes.jsonl.gz) · [Learned weights](contest_win_weights.json)

## Development results

Across 16 boards, the collector found 159 eligible decisions and sampled 127. Fifty came from games with a human tournament proxy and 77 from games against three V9s. All 64 source games reproduced the control's winner, focal score, total steps, focal action counts, offers and settlement claims. The original move on the original chance stream reproduced the winner and game length at every sampled position.

The proposed claim was an immediate settlement in 79 positions, a road followed by a settlement in 20, and a bank trade followed by a settlement in 28. All 710 continuations finished. On one bank-trade position the follow-up settlement could not be completed on either tape. As prespecified, the affected comparisons were excluded. The fit used 226 distinct pairs of actions and 452 matched comparisons across tapes. Claiming gained 56 wins, lost 53 and left the acting player's win outcome unchanged 343 times.

| Alternative to claiming | Alternative lines | Claim gained a win | Claim lost a win | Same win outcome |
| --- | ---: | ---: | ---: | ---: |
| End the turn | 63 | 22 | 12 | 92 |
| Build a road | 48 | 12 | 10 | 74 |
| Make a bank trade | 47 | 7 | 9 | 74 |
| Buy a development card | 46 | 10 | 14 | 68 |
| Build another settlement | 16 | 3 | 5 | 24 |
| Build a city | 8 | 2 | 3 | 11 |

A position can supply multiple alternatives, and both futures share its board and deck. The counts describe spending choices in the development sample. The model's leave-one-board-out error on paired win differences was 0.362, compared with 0.358 for always predicting a tie (root-weighted RMSE). The frozen full-game comparison determines promotion.

## Reproduction

The [candidate snapshot](candidate-runtime.zip) includes the exact evaluator, packaged models, integration tests, and study manifests. The [source patch](policy.patch) applies to release commit `b4551f7e8421a095224d979d00595d36d64cb3e4` and reconstructs every frozen source, model and test file. The development evaluator uses the same source without the fitted `src/colonist_rl/planner/contest_win_weights.json` file. The two freezes record the file hashes and the confirmation runner bindings. [Development freeze](development-freeze.json) · [Confirmation freeze](confirmation-freeze.json)

All 27 focused and released-runner tests passed against the frozen candidate runtime. Refitting from the archived public action features and win outcomes reproduced all 13 coefficients exactly. The fitted checkpoint's SHA-256 is `50e20358b304f523009f4e67a75abc15413fb7934c3eccecb4d9c5e02d654231`.

Use the repository's Python environment with the versions recorded in the freeze. From the repository root, unpack the snapshot and run the following commands to reproduce confirmation.

```sh
study=docs/experiments/v9-contest-win-training
work=runs/reproduce-contest-win
mkdir -p "$work"
unzip -qo "$study/candidate-runtime.zip" -d "$work"
export PYTHONPATH="$PWD/$work/candidate/src"
export PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python -m pytest -q "$work/candidate/tests"
for field in human-proxy all-v9; do
  .venv/bin/python -m colonist_rl.v9_research \
    --manifest "$study/confirmation-$field.json" --output "$work/confirmation/$field" \
    --cache runs/research-cache --workers 6
done
.venv/bin/python docs/experiments/v9-default-contest-comparison/analyze.py \
  "$work/confirmation" runs/research-cache "$work/confirmation-results.json"
```

To reproduce training, copy `candidate` to a separate clean development runtime and omit its fitted weights file. Set `PYTHONPATH` to that copy's `src` directory. Run the same shared runner on the two `development-*.json` manifests with output directories `$work/development-human-proxy` and `$work/development-all-v9`, and the same cache and environment variables. Replay the resulting development states and fit the model with the following commands.

```sh
.venv/bin/python "$study/futures.py" "$work" runs/research-cache "$work/futures" --workers 6
.venv/bin/python "$study/fit.py" "$work" runs/research-cache "$work/futures" \
  "$work/retrained-weights.json" "$work/retrained-fit.json" "$work/retrained-outcomes.jsonl.gz"
```
