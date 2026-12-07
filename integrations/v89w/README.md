# TSVRN9 v89w in the V9 evaluator

Use `tsvrn9-v89w` as a focal arm or opponent in the shared V9 research runner. Set `arm_opponent_lineups` to give different arms their own groups of three opponents. Seats rotate within each board block. Reciprocal 3-vs-1 arms measure each policy's solo win rate against three copies of the other policy.

## Install the pinned engine

From the colonist-rl checkout, with its Python environment set up and Rust and uv available:

```sh
git clone https://github.com/TSVRN9/settlers_of_catan_rl runs/tsvrn9-upstream
git -C runs/tsvrn9-upstream checkout --detach d8f15330c14ecf7e63a310407adc2b6e7b18c265
git -C runs/tsvrn9-upstream apply ../../integrations/v89w/ranked-root.patch
uv pip install --python .venv/bin/python --target runs/tsvrn9-upstream --no-deps stable-baselines3==2.9.2
cd runs/tsvrn9-upstream
PYO3_PYTHON="$PWD/../../.venv/bin/python" cargo rustc --release --locked --manifest-path catan_engine/Cargo.toml -- -C link-arg=-undefined -C link-arg=dynamic_lookup
cp catan_engine/target/release/libcatan_engine.dylib catan_engine.so
```

The linker flags and dylib name above apply on macOS. On Linux, build with `cargo build --release --locked --manifest-path catan_engine/Cargo.toml` and copy `libcatan_engine.so` to `catan_engine.so`. Set `COLONIST_V89W_HOME` to use an installation elsewhere. The runner binds the native artifact, Python bridge files, search settings and checked model digest into its cache.

## Match rules

v89w uses upstream depth-2 expectimax, a 40-offer shortlist, three predicted-acceptable offer branches and up to one predicted-refused branch per decision. It uses the upstream value net to reply and choose among willing partners. The adapter estimates rival hands from public production and hand sizes, with visible funding reserved when deciding an offer. The production referee supplies the legal root menu and owns every settlement. When the native search ranks an unavailable action first, the adapter uses the highest-ranked legal action and records the substitution.

Both sides use the V9 market's three offers per turn, multi-recipient invitations, and accept or decline replies. This cap constrains upstream's haggling. V9 market rules also govern offer ordering and retries. There are no counteroffers in either arm. Win rates therefore measure the policies under shared production V9 rules.


Save a manifest with fresh seeds. This example reproduces the paired development tables on one board.

```json
{
  "version": 1,
  "hypothesis": "Compare each policy against three copies of the other.",
  "role": "development",
  "boards": [3076012626],
  "arms": {"solo-v9": "v9", "solo-v89w": "tsvrn9-v89w"},
  "reference": "solo-v9",
  "opponent_lineup": ["tsvrn9-v89w", "tsvrn9-v89w", "tsvrn9-v89w"],
  "arm_opponent_lineups": {"solo-v89w": ["v9", "v9", "v9"]},
  "max_game_steps": 4000
}
```

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m colonist_rl.v9_research \
  --manifest runs/tsvrn9-match/confirmation.json \
  --output runs/tsvrn9-match/confirmation --cache runs/research-cache --workers 4
```
