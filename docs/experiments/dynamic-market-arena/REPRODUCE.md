# Reproduce the dynamic trading evaluation

These commands reproduce the historical study under its frozen rules. For new
V9 comparisons, use the [shared research harness](../../v9-research.md).

From the repository root, the following suite checks market settlement, counteroffers, policy decisions, the desktop adapter and the existing trade, simulator and observation contracts. The Java cases use the official JSettlers JAR and a JDK. The separate [native game check](native/README.md) runs four Python players through the official server to a terminal winner.

```sh
.venv/bin/python -m pytest -q tests/test_dynamic_market.py tests/test_dynamic_trade_policy.py \
  tests/test_jsettlers_dynamic_worker.py tests/test_jsettlers_practice.py tests/test_jsettlers_trade_finish.py \
  tests/test_contracts.py tests/test_trades.py tests/test_e2e_game.py tests/test_simulator.py \
  tests/test_incoming_trade_risk.py docs/experiments/dynamic-trading/test_audience.py
```

Run the commands from the repository root with the locked project environment installed. The preparation command authenticates the [archived V9 wheel](reference/colonist_rl-0.1.0-py3-none-any.whl), verifies its 149 source and model files, and stages the simulator adapter next to them. Use a fresh runtime directory for this step. Ordinary games use the installed package directly.

```sh
set -e
run=runs/reproduce-dynamic-market
study=docs/experiments/dynamic-market-arena
python=.venv/bin/python
PYTHONPATH=$("$python" tools/prepare_e2e_v9.py "$run/v9")
export PYTHONPATH
export PYTHONHASHSEED=917406 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$run/overlay"
for module in dynamic_market dynamic_trade_policy; do
  unzip -p "$study/reference/purchase-market-v1-native-sources.zip" \
    "src/colonist_rl/$module.py" > "$run/overlay/$module.py"
done
"$python" "$study/limits.py" --base "$run/overlay" --output "$run/limits"
"$python" "$study/verify.py" --output "$run/checks.json"
```

Play all 1,024 primary games and the three comparisons of 256 games each. The number of workers controls concurrency. Decision durations are new measurements on every run. Compare winners, action hashes, trade receipts and purchases for deterministic replay. Reusing an output directory resumes the completed games after checking their assignments and source digests.

```sh
"$python" "$study/arena.py" --boards 512 --workers 4 --overlay "$run/overlay" --output "$run/games"
for variant in first_invited one_submission one_requested_card; do
  "$python" "$study/arena.py" --boards 512 --workers 4 --arms dynamic --fields v9 tournament \
    --overlay "$run/limits/$variant" --output "$run/$variant"
done
```

Score the matched games and preserve their per-seat counts, dice, trade receipts, terminal results and source fingerprints.

```sh
"$python" "$study/score.py" --input "$run/games" --output "$run/results.json" --archive "$run/games.jsonl.gz"
"$python" "$study/diagnostics.py" --archive "$run/games.jsonl.gz" --scores "$run/results.json" --output "$run/diagnostics.json"
"$python" "$study/score_limits.py" --primary "$run/games.jsonl.gz" --base "$run/overlay" \
  --first-invited "$run/first_invited" --one-submission "$run/one_submission" --one-requested-card "$run/one_requested_card" \
  --output "$run/restrictions.json" --archive "$run/restriction-games.jsonl.gz"
```

To verify the published results without replaying games, run these commands in the project environment. The independent diagnostics reconstruct the seven primary win-rate estimates and their intervals from the game records. The restrictions scorer checks the price and audience limits in the archived receipts.

```sh
study=docs/experiments/dynamic-market-arena
set -e
scratch=$(mktemp -d)
.venv/bin/python "$study/score.py" --input "$study/games.jsonl.gz" --output "$scratch/results.json"
.venv/bin/python "$study/diagnostics.py" --archive "$study/games.jsonl.gz" --scores "$scratch/results.json" --output "$scratch/diagnostics.json"
.venv/bin/python "$study/score_limits.py" --primary "$study/games.jsonl.gz" --variants-archive "$study/restriction-games.jsonl.gz" --output "$scratch/restrictions.json"
for report in results diagnostics restrictions; do cmp "$scratch/$report.json" "$study/$report.json"; done
```

To regenerate the win-rate figure with base R installed, run

```sh
.venv/bin/python "$study/plot_wins.py" "$study/results.json" "$study/restrictions.json" "$scratch/win-rates.png"
```
