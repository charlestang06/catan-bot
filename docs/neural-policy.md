# Experimental neural Catan policy

Select `neural-turn-credit-experimental` to use the frozen turn-credit player in a four-seat game. It chooses legal actions directly from the acting player's observation. The package contains the learned board graph and decision heads. Its opening and ordinary moves also use the public-position projection of Lanzenbrecher’s pinned `aru1cjq2` model. Inference runs on the CPU. [Research results and limitations](neural-policy-results.md)

## Install from the release

Use Python 3.11 or later and a .NET 10 SDK. From the dated release checkout, install the Python package and build the local prior bridge. The setup script uses the existing pinned Lanzenbrecher installation, or invokes its installer. The upstream ONNX file is 54 MB. You can set `DOTNET` to the absolute path of your SDK executable.

```sh
uv sync --frozen
./integrations/neural-policy/install.sh
```

To use the wheel in an existing Python environment, download it into the dated checkout and run the commands below from that directory. [Release downloads](https://github.com/charlestang06/colonist-rl/releases/tag/neural-policy-experimental-2026-12-06)

```sh
python -m pip install ./colonist_rl-0.1.0-py3-none-any.whl
export COLONIST_LANZENBRECHER_HOME="$PWD/runs/lanzenbrecher"
./integrations/neural-policy/install.sh
```

Keep that environment variable set when invoking `colonist-rl` or importing the actor from another directory.

The default installation lives in `runs/lanzenbrecher` in the checkout. To use another location or call the installed package from elsewhere, set `COLONIST_LANZENBRECHER_HOME` to the same absolute path during installation and use. Set `COLONIST_NEURAL_PRIOR_DIR` to override the bridge directory. The loader verifies the external model’s SHA-256 and the packaged tensor checksum. The production evaluator binds these identities, the bridge and its runtime libraries into its cache. [Native setup](../integrations/lanzenbrecher/README.md) · [External dependency terms](../THIRD_PARTY.md)

## Run a game or a paired comparison

```sh
uv run colonist-rl simulate --candidate neural-turn-credit-experimental \
  --opponent-lineup v10 v10 v10 --games 1
```

The example manifest plays the neural player and its V10 reference in each of the four physical seats of one board. Both use the production multi-offer market. A one-board run exercises the integration. The archived research panels used independent board sets and matched seats.

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run python -m colonist_rl.v9_research \
  --manifest examples/neural-policy/manifest.json \
  --output runs/neural-example --cache runs/neural-cache --workers 1
```

[Example manifest](../examples/neural-policy/manifest.json) · [Production evaluator](v9-research.md)

## Use the actor in Python

```python
from colonist_rl.neural_policy import load_policy

with load_policy() as player:
    player.begin_game()
    action = player.act(view)
```

`view` is the engine’s seat-facing `Observation` for a legal decision. The production driver also calls `propose_quote(view, history)` for proposals and `choose_partner(view, quote, willing)` for final partner selection. Incoming replies and discards use `act`. Use one actor per seat or worker, call `begin_game()` for a new game, and close it when finished. The external prior starts on its first ordinary inference. For historical observation files, post-opening inference requires the public development deck count and each rival’s public resource belief. Current simulator observations provide both. [Actor source](../src/colonist_rl/neural_policy/actor.py)

## Check the results without running games

```sh
python3 docs/research/neural-policy/verify.py
```

The verifier reconstructs all 16 published paired intervals from compact board-level evidence. On the two panels reserved after selecting the averaged checkpoint it gained **11.72 percentage points** against V10 and lost **14.84 points** against experimental V11. A stronger result against one opponent did not transfer to the other. The game outcomes, uncertainty, inference timing and historical rule differences are reported together. [Results](neural-policy-results.md) · [Board evidence](research/neural-policy/paired-wins.json)

The macOS ARM64 port reproduced all 833 archived callback choices and all 11,829 conditional scores exactly. [Inference parity record](research/neural-policy/actor-parity.json)

The CPU bridge includes Linux support using the native runtime for the installed architecture. Original training and experiment sources accompany the dated experimental release. [Release files](https://github.com/charlestang06/colonist-rl/releases/tag/neural-policy-experimental-2026-12-06)
