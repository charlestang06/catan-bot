# Reproduce the beginner strategy paper

The portable inputs and charts belong to the illustrated Sphinx paper [From the first settlement to the tenth point](../../website/catan-strategy.md). Its [protocol](PROTOCOL.md) fixes the two opening interventions and the market definitions.

## Regenerate the tables and figures

Run from the repository root. The portable inputs include the released V13 game projection, the complete new observation tapes for 64 games, and the paired opening outcomes for 64 boards. The human archive is tracked under `docs/experiments/tournament-replays-2026-12-02/data`. Tables, desktop SVGs, and narrow-screen SVGs are written into the website.

```sh
cd research/beginner-strategy
shasum -a 256 -c data/SHA256SUMS
uv run --no-project --python 3.13 --with matplotlib==3.11.2 --with numpy==2.5.5 figures.py
uv run --no-project --python 3.13 --with numpy==2.5.5 opening_results.py
cd ../..
uv run --no-project --with-requirements website/requirements.txt python -m sphinx -W -b dirhtml website website/_build/html
```

The compact inputs suffice to regenerate the article on a machine without a native bot installation. Each released row carries the original cache binding digest. The new observations retain original and settled terms, ordinary moves, board geometry and legal robber choices. The single record in `data/enrollment.jsonl.gz` contains the registered manifests, shared runtime and checkpoint identities, and cache keys for all new blocks. Game numbers identify simulated boards. The simulator’s table turn 6 is the first normal turn. Seat numbers in the raw collection start at zero. The reader tables use draft seats one through four.

## Regrade the original confirmation independently

Extract `data/confirmation.zip` in a temporary directory. Inside the archive, `SHA256SUMS` authenticates the contents; `grade.py` reconstructs comparisons against both control players and the release qualification decision from the numerical projections. Compare its JSON to `data/confirmation-grade.json`.

```sh
paper_dir="$PWD/research/beginner-strategy"
unpack=$(mktemp -d)
unzip -q "$paper_dir/data/confirmation.zip" -d "$unpack"
(cd "$unpack" && shasum -a 256 -c SHA256SUMS)
uv run --no-project --python 3.13 --with numpy==2.5.5 "$unpack/grade.py" "$paper_dir/data/confirmation.zip" \
  --stage confirmation --analysis 8b4d6aaeb9f3998f53d96c5e73ef2cbf95baf9f5de1fb196c6744dc88ecbe9ed \
  --registration b4b785a3644bf4a536d6e6d372dfbb5f038316f70dfd1e5eb3898d66ad7e814b \
  --repeat 4c52ad0ce7e2544bbcbcb5a231556596982fa7254594486894cf5302ecbece07 \
  --archive-sha d39fb4d06ce8da974f644527971aa7d03b7b28f26eccfb3758907c1940293f8b
```

## Repeat the production games

Restore the released evaluator and authorized models using the [V13 release instructions](../scored-buyer/README.md#restore-the-full-game-evaluator). Keep its shell environment, including one-thread and hash seed settings. Set `RESEARCH_PY` to that environment’s Python. Set `STUDY_TREE` to the restored evaluator and `HISTORICAL` to the existing original qualification’s `native-singleton-buyer-referee-strength/results` directory when checking old results. The steps below make two copies of the release. The first adds the recorder; the second also permits playing only a registered subset of seats on a board where a move changes.

```sh
paper_dir="$PWD/research/beginner-strategy"
work=$(mktemp -d)
cp -R "$STUDY_TREE" "$work/evaluator"
(cd "$work/evaluator" && patch -p1 < "$paper_dir/evaluator.patch")
cp "$paper_dir/recorder.py" "$work/evaluator/src/colonist_rl/beginner_recorder.py"
cp -R "$work/evaluator" "$work/paired-evaluator"
(cd "$work/paired-evaluator" && patch -p1 < "$paper_dir/changed-seats.patch")
export PYTHONPATH="$work/evaluator/src"
for stage in smoke development confirmation; do
  "$RESEARCH_PY" -B -m colonist_rl.v9_research --manifest "$paper_dir/$stage.json" \
    --output "$work/$stage" --cache "$work/cache" --workers 3
done
"$RESEARCH_PY" -B "$paper_dir/project.py" parity "$HISTORICAL" "$work"
export PYTHONPATH="$work/paired-evaluator/src"
"$RESEARCH_PY" -B "$paper_dir/pairs.py" "$work/confirmation" "$work/cache" "$work/pairs/out"
for phase in archive development pairs; do
  "$RESEARCH_PY" -B "$paper_dir/project.py" "$phase" "$HISTORICAL" "$work"
done
"$RESEARCH_PY" -B "$paper_dir/test_study.py"
```

Same-selector aliases in each manifest allow the stock shared runner to write a single immutable four-seat recording block. In the second pass the runner binds the enrolled setup transformations and the affected seats into each cache key. The comparison is computed in the analysis from the actual stock and alternative gameplay rows, restoring the identical stock trajectory only where the prescribed setup is identical. The shared runner’s comparison between its duplicate aliases has no scientific meaning. The emitted per-game latency measurements depend on the host and load. A hardware or runtime change belongs in a newly labeled reproduction.
