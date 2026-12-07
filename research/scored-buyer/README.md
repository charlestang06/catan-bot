# Reproduce the Compact256 scored buyer

The experimental buyer keeps V12's native 256-visit physical search, offers and seller replies. At the buyer's final choice, it asks native Compact256 and V11 to choose from the same payable prices. If they disagree, the buyer compares their choices and walking away on two shared, publicly supportable hidden-card assignments. It switches to V11 only when V11's mean predicted win probability exceeds every distinct alternative by more than `0.000001`. A failed funding check or an unavailable scorer keeps the native choice. [Exact buyer and receipt verifier](native_singleton_buyer.py)

## Replay a recorded decision

Use the project's Python environment with its pinned Catanatron and Python dependencies. Run these commands from a clone containing the V12 release tag. The replay reads recorded predictions and cash receipts. It runs locally without a GPU, scoring process or model download.

```sh
git fetch origin tag v12.0.0
python -B research/scored-buyer/scored_buyer.py replay --show 902689203 2 32
```

On turn 32, seat 2 bought twice. At the second invitation, seat 0 offered one grain for one lumber and one wool under its counteroffer. Seat 3 would take two wool for one grain and one ore at the original price. The owner could also walk away. The same two sampled hands produced the following estimates of the owner's win probability.

| Choice | First sample | Second sample | Mean |
| --- | ---: | ---: | ---: |
| Withdraw | 54.57% | 53.63% | 54.10% |
| Native chooses seat 0's counter | 56.65% | 56.48% | 56.56% |
| V11 chooses the original with seat 3 | 57.81% | 56.69% | 57.25% |

The scorer selected V11. The referee recorded two wool paid to seat 3 and one grain and one ore received. The predictions explain the chosen price. The game supplies one observed continuation. [Buyer decisions and referee payments](repeat-receipts.json.gz)

The command replays **all 385 reviewed menus across 64 buyer assignments on 16 boards**. Native and V11 agreed on 209. The model reviewed 176 disagreements, retained native on 150 and switched to V11 on 26. Seven switches paid an original, 13 paid a revision and six withdrew. For every assignment, the historical actor checks the score margin, the live prices, settlement or cancellation, and the referee's separate cash totals. With the original shared cache, add `--cache /path/to/cache` to authenticate the source blocks against the independent repeat and match every published field to the original. [Repeat outcomes and block fingerprints](../../docs/experiments/v13-pricing/w10-referee-screen-two.zip)

## Where the paired wins changed

Across the two development screens, native and the scored buyer finished in the same place on all 81 assignments where the buyer kept every native choice. The other 31 assignments contained six gained wins and two reversals against native. The net difference across all 112 pairs was four wins. Grouping games by a decision made during play describes the observed outcomes. It cannot establish how changing a different price would affect a future game.

```sh
python research/scored-buyer/scored_buyer.py compare
```

The two screens together gave the buyer a +3.57 percentage-point paired advantage against native, with a 95% board-resampled interval of −1.79 to +8.93. Against V11 the difference was +9.82 points, with an interval of +1.79 to +17.86. [Paired outcomes and uncertainty calculation](../../docs/experiments/v13-pricing/w10-referee-cross-stage.zip)

## Restore the full-game evaluator

The original selector is `compact256-native-v11-singleton-buyer`. The restore command assembles its historical production research runner in a new directory. It reads 157 files from the V12 Git revision, the published first-party Python source and configuration, and eight local study inputs. The local inputs include research checkpoints, warmup examples and the historical V8 reference archive. The `materials` command lists their relative paths and SHA-256 fingerprints. The native model, value service and .NET runtime require separate authorized installations. [Source inventory and three original test modules](source.zip) · [Model and bridge terms](../../THIRD_PARTY.md#v12-compact256)

```sh
export REPO_ROOT="$(pwd)"
export RESEARCH_PY="$(python -c 'import sys; print(sys.executable)')"
export STUDY_TREE=/absolute/path/to/new-scored-buyer
"$RESEARCH_PY" research/scored-buyer/scored_buyer.py materials
"$RESEARCH_PY" research/scored-buyer/scored_buyer.py restore "$STUDY_TREE" \
  --materials /absolute/path/to/authorized/study-source

export COLONIST_COMPACT256_PACKAGE=/absolute/path/to/native-compact256
export COLONIST_COMPACT256_OSP_BRIDGE="$REPO_ROOT/src/colonist_rl/adapters/osp_catanatron"
export COLONIST_COMPACT_MODELS=/absolute/path/to/compact-checkpoints
export COLONIST_COMPACT_VALUE_BIN="$COLONIST_COMPACT_MODELS/trade-value-native"
export PYTHONHASHSEED=917406 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export BLIS_NUM_THREADS=1 DOTNET_PROCESSOR_COUNT=1 RAYON_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
"$RESEARCH_PY" research/scored-buyer/scored_buyer.py verify "$STUDY_TREE"
```

The checkpoint directory provides the buyer's `value-gptq4-g128.onnx` and the V11 control's `full-dynamic8.onnx` and `opening-prior-native` service. The verification reads their manifests and fingerprints without starting a game. The original evaluator fingerprint is `8cdd1fc437a3d1a862bf7028690404ab1a2376b550e49b22a4267b2c5186a4b2`. The complete runtime fingerprint includes the host, Python, dependencies and engine. An exact reproduction requires `matches_repeat_host_and_runtime` to be true. A run with a different fingerprint is a new measurement on the same boards.

Use the restored `src` directory as a Python import root in the prepared project environment. The scripted market tests exercise the historical actor and production referee with controlled worker responses.

```sh
cd "$STUDY_TREE"
PYTHONPATH="$STUDY_TREE/src" "$RESEARCH_PY" -B -m pytest -q -c /dev/null \
  -p no:cacheprovider tests/test_native_singleton_buyer*.py
```

The following command reproduces the independent development repeat on its original boards. It requires the historical Apple Silicon worker, Metal device and CPU value service. It uses the production multi-offer market, clockwise replies, public bank and discard information, and a shared cache. Fresh strength comparisons need their own preregistered boards, independent of these 16 development boards and the registered confirmation panel. [Exact development manifest](repeat-manifest.json) · [Shared runner and cache](../../docs/v9-research.md)

```sh
PYTHONPATH="$STUDY_TREE/src" "$RESEARCH_PY" -B -m colonist_rl.v9_research \
  --manifest "$REPO_ROOT/research/scored-buyer/repeat-manifest.json" \
  --output "$STUDY_TREE/results/repeat" --cache "$STUDY_TREE/results/cache" --workers 1
```
