# Reproduce the negotiated price comparison

Use the project Python environment from the repository root. Re-scoring requires the original published dynamic-game archive, the challenger archive, and NumPy. It takes no gameplay or model loading.

```sh
study=docs/experiments/negotiated-pricing
scratch=$(mktemp -d)
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python "$study/report.py" \
  --input "$study/games.jsonl.gz" --output "$scratch/results.json"
cmp "$scratch/results.json" "$study/results.json"
```

To play the games again, stage a fresh authenticated runtime and freeze the three pricing/market modules in their own directory. The data collector uses the original arena for play, and replaces only the focal outgoing price wrapper. A source fingerprint in each game records the original and extended market versions, incumbent, candidate, arena, imported engine, release, experiment script and protocol. Check the candidate, extended market and incumbent module digests against the published results.

```sh
set -e
study=docs/experiments/negotiated-pricing
run=runs/reproduce-negotiated-pricing
python=.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=917406
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
PYTHONPATH=$("$python" tools/prepare_e2e_v9.py "$run/v9")
export PYTHONPATH
mkdir -p "$run/overlay"
cp src/colonist_rl/dynamic_market.py src/colonist_rl/dynamic_trade_policy.py \
  src/colonist_rl/negotiated_pricing.py "$run/overlay/"
"$python" "$study/evaluate.py" --overlay "$run/overlay" --output "$run/games" --workers 8
"$python" "$study/report.py" --input "$run/games" \
  --output "$run/results.json" --archive "$run/games.jsonl.gz"
```

Rerun the evaluation command against its existing game directory to resume. Board results, consent histories and action digests are deterministic. Wall-clock times depend on concurrency and hardware. The archive includes eight control parity replays followed by the 512 challenger rows in board order. A row's `stage` identifies the challenger or control replay. Its roster assigns opponent identities. Its `policies` array records which outgoing wrapper and ordinary responder actually ran in each seat.

The original arena's `quote_journal` lists turn, proposer, ordinal, audience, offered resource vector, requested vector, replies in arrival order, settled partner and newly legal purchase kinds. Resources are ordered wood, brick, sheep, wheat and ore. The `matched_price_probes` list records the incumbent's hypothetical opening price on challenger turns that actually opened one-for-one. Where the reference asks for the same resource for two cards, its replies and selected partner come from isolated responder copies. Focal quote versions map onto focal journal entries in order and identify retries before intervening simulator state changes.

The scorer validates both archives and their sources, every assignment, the initial board and deck, common dice turns, the focal/opponent policy classes, negotiated quote receipts and registered control replays. An independent computation reproduces each win interval and the exact test. Ratios are totals over actual transactions and use board-stratified bootstrap intervals. The original game records retain the complete purchased-action counts, including setup placements and free roads.
