# Historical neural policy source

The experimental release includes a separate `colonist-neural-research-source.tar.gz` asset. It contains first-party collection, training and evaluation code for the neural policies described in the [results note](../../docs/neural-policy-results.md). The public repository supplies the deployed policy interface. The source archive preserves the historical research layout so readers can trace how the weights and comparisons were produced.

## Reading the archive

| Experiment | Source entry points inside the archive |
|---|---|
| Graph imitation, 32,000 updates | `runs/e2e-v9/queue-large-imitation.py` assembles the authenticated corpus and invokes `colonist_rl.e2e_imitation`. Its data and model definitions are in the `imitation-1024` runtime. `runs/e2e-v9/select-large-1024.py` records the training choice. See `frozen/graph-training-registration.json` for the fitted settings. |
| Production V9 and historical V8 benchmarks | `docs/experiments/e2e-v9/large-production-market/`, `pretrained-prior/` and `pretrained-locked-test/` contain the production controls, inference bridge source, registered test and recount. `runs/e2e-v9/verify-current-large-v8.py` verifies the separate single-offer benchmark. |
| Domestic trading, whole turns and public-event memory | `tools/e2e_domestic_crossover.py`, `tools/e2e_whole_turns.py`, `tools/e2e_fit_whole_turns.py`, `tools/e2e_public_memory_data.py` and `tools/e2e_public_memory_fit.py` contain the interventions and learners. The companion study directories under `docs/experiments/e2e-v9/` preserve their protocols and runner code. |
| Championship opening | `docs/experiments/e2e-v10-v11/championship-opening/{register,encode,learn,deployed}.py` registers the data, encodes human and search opening choices, fits the opening residual, and composes it with the prior. |
| Terminal league and checkpoint averaging | `docs/experiments/e2e-v10-v11/paired-terminal-league/{design,credit,trainer,evaluate}.py` advances two actors on shared games. `terminal-tail-average/study.py` averages the registered snapshots and constructs the comparison. The accompanying `field-reweighted-league`, `joint-turn-ppo`, `joint-league`, `championship-league` and `championship-horizon` directories contain the inherited trainers and actor definitions. |
| Whole-turn student against V10 and V11 | `docs/experiments/e2e-v10-v11/turn-sequence-forks/` contains the native teacher. `sequence-learning/` contains the equal-cost ordinary control, guided fit and independent choice checks. `whole-turn-benchmark/` contains the production field analysis. |

## Verifying and rebuilding

Use Python 3.10 or newer. The commands below read and copy source files. Run them from the extracted `colonist-neural-research-source` directory.

```sh
python3 research/neural-policy/build_archive.py verify .
python3 research/neural-policy/build_archive.py build --source-root . --output ../rebuilt.tar.gz
python3 research/neural-policy/build_archive.py runtime . imitation-1024 ../imitation-src
```

The runtime command creates a new import root containing the historical `colonist_rl` package. The index `frozen/runtimes.json` records every module for each runtime. Identical module versions use a single file in the archive. The terminal league used `league-factory`; the V9 whole-turn and public-event studies have their own named packages. Each entry in `SOURCE-CONTENTS.json` has a byte count and SHA-256 digest. The builder fixes member order, permissions, ownership and timestamps. Using the same Python/zlib compressor reproduces the published compressed bytes.

The tagged release `neural-policy-experimental-2026-12-06` publishes the digest for `colonist-neural-research-source.tar.gz` in its checksum manifest. In an empty download directory, the following commands fetch both assets from that tag and verify the source archive against its entry. [Published SHA256SUMS](https://github.com/charlestang06/colonist-rl/releases/download/neural-policy-experimental-2026-12-06/SHA256SUMS)

```sh
gh release download neural-policy-experimental-2026-12-06 --repo charlestang06/colonist-rl \
  --pattern SHA256SUMS --pattern colonist-neural-research-source.tar.gz
awk '$2 == "colonist-neural-research-source.tar.gz" { print; n++ } END { if (n != 1) exit 1 }' \
  SHA256SUMS > neural-source.sha256 && shasum -a 256 -c neural-source.sha256
```

From this source bundle or the public checkout the [outcome verifier](../../docs/research/neural-policy/verify.py) reproduces every reported paired interval without weights or extra games. The historical fitters consume additional inputs. The graph fit began from a particular earlier checkpoint and used authenticated demonstration shards, teacher preferences and a fixed validation split. The opening fit used original tournament and search examples. The terminal league depends on its starting weights and optimizer state, upstream opponents, search and inference runtimes, full native trajectories and intermediate snapshots. Exact original fits and complete arena runs require those inputs under the paths in their protocols. The extracted source supports code inspection and restoration of its historical Python packages independently of those inputs.

## Selection and provenance

The archive admits original first-party Python source, selected shell launchers, first-party .NET bridge source, the compact public results evidence, selected protocol and implementation metadata, and the repository license. Source identities are checked against the four graph learner digests, the terminal learner’s frozen implementation, and the surviving V9 study code archives. The historical V9 Python project configuration and terminal league’s external native identities are included under `frozen/`. It includes no model weights, external engine packages or binaries, gameplay dumps, live queue plans or logs, personal machine settings, or subsequent unfinished experiment outputs. Human and third-party training material and upstream pretraining boards are outside the asset. One shell launcher resolves its optional .NET SDK default from PATH. Its original digest and this portability edit are recorded in `frozen/verification.json`. Some historical commands refer to those external inputs when verifying a study. [Builder](build_archive.py)
