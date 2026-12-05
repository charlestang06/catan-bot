# External four-player V10 benchmarks

All V10 seats load `v10-ladder` from the stable `v10.0.0` wheel built from `b7ba843e822a42874f4cac659d0cd567f10f5d39`. The Git tag points to the release merge `f73adf2405f77bc3398ee50053d16b693cec1f3d`, which has identical package sources and dependency lockfile. The wheel attached to the GitHub release matches the benchmark wheel byte for byte. The frozen runs used Python 3.13.2 and the receipt's locked NumPy, Torch and Catanatron dependencies on macOS arm64. [Release assets](https://github.com/charlestang06/colonist-rl/releases/tag/v10.0.0) · [Wheel and bundled policy asset checksums](v10.0.0-wheel-receipt.json)

The common design is four players on the classic board, victory at 10 VP, reciprocal one-versus-three fields, and all four seat rotations per board and field. Each pairing uses the same board seed and focal seat. Native random streams start from the same seed within a board where supported and can diverge as games take different actions. The unit for uncertainty is a whole board. We report actual wins and unresolved capped or failed assignments, pair complete boards, and use a 50,000-draw board percentile bootstrap and a two-sided exact board sign-flip test. The two-board intervals have low resolution. The fields measure how each entrant does with three copies of the other policy. There is no promotion criterion and there is no pooled estimate across referees.

## Common runtime

Use the attached release wheel or build it from a disposable checkout at the source commit in the receipt. The build recipe uses `uv` 0.12.13. With `study` pointing at this experiment directory, run the pinned build as follows.

```sh
cd "$v10_checkout"
git switch --detach b7ba843e822a42874f4cac659d0cd567f10f5d39
uv sync --frozen --no-dev --no-install-project
uv build --wheel --out-dir "$v10_checkout/dist"
shasum -a 256 "$v10_checkout/dist/colonist_rl-0.1.0-py3-none-any.whl"
uv pip install --python .venv/bin/python --no-deps "$v10_checkout/dist/colonist_rl-0.1.0-py3-none-any.whl"
v10_python="$v10_checkout/.venv/bin/python"
export PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
unset PYTHONPATH
```

The wheel hash is `e650306e0651641a505292599f2e07f53f6802de9d2ca768710e905a6eb14656`. For an installed selector check, run `"$v10_python" -c 'from colonist_rl.dynamic_play import dynamic_v9_identity; print(dynamic_v9_identity("v10-ladder"))'`. The final component should be `multi-offer-premium-ladder`.

## AlphaBot

The existing AlphaBot integration runs the released Rust search against native engine state. Its model and rollouts see opponents’ resource and development cards and clone the referee's RNG and development deck order. Its root filters out domestic proposals but still answers them. The Rust referee can offer one or two cards of a single resource for one of another. V10 quotes use the released selector, with any quote outside that menu skipped and counted. The adapter enforces the original audience and chooses among willing partners in V10 order, with up to three actual proposals per turn. Native affordability-gated reply prompts mean that an invited seat without the requested card does not receive a decision. The V10 adapter receives its own cards and public state, with hidden theft and discard details removed unless applicable to its seat. The native referee controls the legality of all actions. [AlphaBot policy and rollout source](https://github.com/Eli6th/catan-rl/blob/021279c56834b6203480e5292e1de7246e47bd68/rust/catan-env/src/alpha.rs) · [Native engine and trade menu](https://github.com/Eli6th/catan-rl/blob/021279c56834b6203480e5292e1de7246e47bd68/rust/catan-core/src/game.rs)

The production evaluator has no interface for the Rust bot's native game object and full-state rollouts. Reusing the native referee preserves those mechanics and matches the original checkpoint reproduction. The historical V8 arena, seeds and numbers stay separate.

```sh
git clone https://github.com/Eli6th/catan-rl.git "$alpha_checkout"
git -C "$alpha_checkout" switch --detach 021279c56834b6203480e5292e1de7246e47bd68
mkdir -p "$alpha_checkout/rust/catan-sim/src/bin"
cp "$study/alphabot/match.rs" "$alpha_checkout/rust/catan-sim/src/bin/v10-match.rs"
(cd "$alpha_checkout/rust" && cargo build --locked --release -p catan-sim --bin v10-match)
"$v10_python" "$study/alphabot/tournament.py" "$alpha_checkout/rust/target/release/v10-match" \
  "$alpha_checkout/models/catan-512.ctnn" --manifest "$study/alphabot/confirmation.manifest.json" \
  --workers 4 > alpha-games.jsonl
"$v10_python" "$study/paired.py" "$study/alphabot/confirmation.manifest.json" alpha-games.jsonl alpha-summary.json
```

Use the [development manifest](alphabot/smoke.manifest.json) for the two full smoke games. Timing measures AlphaBot's native calls and V10’s bridge round trips, including observation serialization. For game caps, exact lineups, board seeds, and binary hash at scoring, see the [confirmation manifest](alphabot/confirmation.manifest.json).

## Dobre's StacSettlers POMCP

The published Open Seat `pomcp` preset uses a factored belief, POMCP, explicit partially observable move enumeration, PUCT with Cₚ = 4, conditioned human action-type tree seeding at temperature 7, conditioned typed rollouts, three offers per turn and four search threads. This matches the defining choices of TPOMCP-TS-CR in thesis §8.5. The original Open Seat preset uses 10,000 iterations. The reduced-budget benchmark changes only the iteration limit among the POMCP flags. [Dobre's dissertation, §8.4–8.5](https://era.ed.ac.uk/handle/1842/35534) · [Open Seat bridge configuration](https://github.com/OfficialLahusa/Lanzenbrecher/blob/aabaa1912bd971265109e3eab15f9a340878142a/Bridges/stacsettlers/play.py)

The production evaluator cannot host StacSettlers’ Java MCTS robots, their factored belief updates, or their first-accept negotiation chat. Games use the pinned StacSettlers server, with trades and chat enabled, hidden hands, hidden VP cards, unlimited resource bank, forced placement for Road Building, only robbery victims with cards, and StacSettlers' win timing. The bridge seeds the board and game RNGs, fixes the first seat to zero, and preserves order of the requested robots. POMCP search and asynchronous replies may vary across repeats. The adapter masks hidden discard types and removes the nominal resource bank that could expose those types in aggregate. V10 can answer original offers and propose its released terms, and it declines counteroffers for which the released selector has no pricing path. The first original acceptance settles through StacSettlers’ chat. [StacSettlers rules](https://github.com/OfficialLahusa/Lanzenbrecher/blob/aabaa1912bd971265109e3eab15f9a340878142a/Bridges/RULESET.md)

Use JDK 17 and Apache Maven 3.9.11 or compatible tooling. These changes remove the unavailable DeepCatan Git LFS dependency, fail if anyone requests the unused neural seeder, and time native POMCP searches. The human action-type distribution is the tracked data file of the pinned StacSettlers revision.

```sh
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/sorinMD/StacSettlers.git "$stac_checkout"
GIT_LFS_SKIP_SMUDGE=1 git -C "$stac_checkout" switch --detach 8185c5e8fb3d8feee5557e83d398423d92d9cc38
"$v10_python" "$study/stacsettlers/prepare_source.py" "$stac_checkout"
cd "$stac_checkout"
for item in JavaBayes:JavaBayes.jar mdp-library:mdp-library.jar weka:weka.jar MCTS:MCTS-1.0.jar; do
  mvn -N org.apache.maven.plugins:maven-install-plugin:2.5.2:install-file \
    -DgroupId=local -DartifactId="${item%%:*}" -Dversion=1.0 -Dpackaging=jar \
    -DgeneratePom=true -Dfile="lib/${item#*:}"
done
mvn -DskipTests package
cp -R "$lanzen_checkout/Bridges/stacsettlers" "$stac_bridge"
"$v10_python" "$study/stacsettlers/prepare_bridge.py" "$stac_bridge"
export STACSETTLERS_JAR="$stac_checkout/target/STACSettlers-1.0-bin.jar"
export STACSETTLERS_CLASSES="$stac_bridge/build"
"$v10_python" "$stac_bridge/stacsettlers.py"
"$v10_python" "$study/stacsettlers/run.py" --manifest "$stac_manifest" --bridge "$stac_bridge" \
  --type-pdf "$stac_checkout/mcts.game.catan.typepdf.HumanActionTypePdf.dat" \
  --out "$stac_output" --workers 2 > stac-games.jsonl
```

The JAR hash in each manifest binds the exact build used. Maven rebuilds can differ in archive timestamps, so record the new digest in a new reproduction manifest. The [native records archive](stacsettlers/native-records.tar.gz) contains each simulation config, native log, referee tape, bridge receipts, and game row. POMCP latency is elapsed search time including waits for its search threads. V10 latency is elapsed decision time inside its Python process. The timings describe those different measured regions.

## Lanzenbrecher

The shared production evaluator cannot load the native C# information-set search or reproduce the upstream Open Seat market. We used Lanzenbrecher Arena’s `table` mode at `aabaa1912bd971265109e3eab15f9a340878142a` and the published `aru1cjq2` network. The opponent runs `MaxN=is` with 64 search iterations per decision and default 16-leaf batches. This is a light search budget compared with the native 5,000-iteration default. Native information-set search and V10's `needs: view` keep opponents’ hands private. Native rulebook trade offers, counters and proposer selection are enabled and V10 uses the released offer/response/partner policy through Open Seat. Standard resource bank and 10 VP apply. The referee has a 300-round cap, in addition to the per-run wall cap in the manifest. [Arena reference implementation](https://github.com/OfficialLahusa/Lanzenbrecher/blob/aabaa1912bd971265109e3eab15f9a340878142a/Arena/Program.cs) · [Published network](https://huggingface.co/Lahusa/lanzenbrecher-state-value-net)

The forward field reuses the bridge chat's frozen pilot where source, model, budget, board, rules and seat match. The reciprocal field seats one Lanzenbrecher and three V10 instances on those same maps. The preflight played four complete all-V10 Open Seat games, one per focal seat, with the same bridge and an independent map. The separate short-budget pilot, if present in the bridge chat’s directory, has a different budget and map. The all-Lanzenbrecher control is an optional comparison inside that chat’s pilot. Only matching forward and reciprocal fields enter the reciprocal score here.

```sh
git clone https://github.com/OfficialLahusa/Lanzenbrecher.git "$lanzen_checkout"
git -C "$lanzen_checkout" switch --detach aabaa1912bd971265109e3eab15f9a340878142a
git -C "$lanzen_checkout" apply "$study/lanzenbrecher/macos-onnx.patch"  # macOS CPU
dotnet build "$lanzen_checkout/Arena/Arena.csproj" -c Release -p:DownloadStateValueNet=false
arena="$lanzen_checkout/Arena/bin/Release/net10.0/Arena.dll"
curl -fL https://huggingface.co/Lahusa/lanzenbrecher-state-value-net/resolve/main/state_value_net-aru1cjq2.onnx -o "$lanzen_net"
shasum -a 256 "$lanzen_net"
export DOTNET_PROCESSOR_COUNT=2 DOTNET_GCHeapCount=2
v10="V10=command:$v10_python $study/lanzenbrecher/open_seat_v10.py"
lanzen="Lanzen=$lanzen_net=MaxN=is"
COLONIST_OSP_RECEIPTS="$output/forward-receipts" dotnet "$arena" table \
  --challenger "$v10" --baseline "$lanzen" --seed-base 932418200 \
  --iterations 64 --parallel 2 --max-games 8 --max-minutes 14 --provider cpu > "$output/forward.log" 2>&1
COLONIST_OSP_RECEIPTS="$output/reciprocal-receipts" dotnet "$arena" table \
  --challenger "$lanzen" --baseline "$v10" --seed-base 932418200 \
  --iterations 64 --parallel 2 --max-games 8 --max-minutes 30 --provider cpu > "$output/reciprocal.log" 2>&1
"$v10_python" "$study/lanzenbrecher/summarize.py" "$output"
```

The model hash is `798e8bce4cfb7ea4cb140be2bff5c41ea6a425b8dd7a179eb2184ea79ed67207`. Apply [the resume patch script](lanzenbrecher/prepare_arena_resume.py) to a separate copy of the pinned source. The benchmark used .NET 10.0.404's Roslyn compiler with [this build command](lanzenbrecher/build_arena_resume.py), reusing the original binary's Agents, Common, runtime, and package dependencies. The patched Arena accepts `BENCH_TABLE_GAMES` with one-based original assignment indices and logs each seat's elapsed action times. The [continuation manifest](lanzenbrecher/forward-resume.manifest.json) defines its actual assignment set and wall cap. The original Arena reports overall game duration and Open Seat timing. The published logs replace machine-local executable and adapter paths in their headers. Their [published checksums](lanzenbrecher/published-logs.sha256) cover those copies.

## PSRO4 v2

See [the checkpoint and compute audit](PSRO4-v2.md).
