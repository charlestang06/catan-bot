# Matched v7 gameplay

The board book contains 417 distinct physical layouts, 1,668 focal seat assignments, and source digests for all 120 files in the frozen native package. The freezer compares the layouts to 1,291 earlier physical layouts. Every arm starts from a fresh corrected referee and private per-seat planner instances. The even seed group faces three protected v7 planners. The odd group rotates the clockwise order of a protected v7 rival, an ore–wheat–sheep specialist and a port specialist. [Frozen layout, seat, source and chance book](boards.json)

All players receive their normal observations. The driver sends the exact offer with its native ID and the recipient resolves it from their actual hand. It checks offer legality, preservation of a protected price, any blocked incumbent winning route, and the absence of a proven own finish before sending a fallback. It selects the returned ordinary move from the current exact menu, reconciles card conservation, and requires a terminal winner at the victory threshold. The same seeded deck shuffle, turn-indexed dice and turn/ordinal-indexed steals pair the chance across arms. Proposal time excludes the price-preservation and finish audits. Separate processes measure elapsed time under concurrent load. [Game driver](run.py)

## Reproduction

Run from the repository root with the project's locked interpreter. The source exports below use the published game revision and prior archived physical board manifests. The historical manifests serve only to exclude duplicate layouts.

```sh
uv sync --locked --extra dev
run=runs/v7-trade-promotion
study=docs/experiments/v7-trade-promotion
mkdir -p "$run/native" "$run/prior"
git archive a691c401256c738205284ade398be7f0abc2c775 src | tar -x -C "$run/native"
git archive 119db9e4845d4930355348bdf8363d50e0f0602b docs/experiments/trade-pass-value docs/experiments/trade-build-value | tar -x -C "$run/prior"
export PYTHONPATH="$PWD/$run/native/src"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$study/games/freeze.py"
.venv/bin/python "$study/games/run.py" seal --arms default learned candidate
for panel in smoke development pilot confirmation; do
  .venv/bin/python "$study/games/run.py" run --panels "$panel" --arms default learned candidate --workers 8
  .venv/bin/python "$study/games/run.py" publish --panels "$panel"
done
```

The separate smoke verifier uses the repository’s normal `_MatchDriver.maybe_offer`, `opponent_action` and `step` entry points with all three current v7 opponents. Run `.venv/bin/python "$study/games/official_smoke.py"` after publishing the smoke archive. It independently matched all twelve histories, winners, and focal sent/accepted counts. [Native dispatcher receipt](smoke/official-replays.json)

The cache under `runs/v7-trade-promotion/games` stores atomic board–seat–arm results keyed by input identity. Existing records from the same inputs are reusable after interruption. The archive contains one matched row per board and seat with all arm runs. For changed decision inspection, `simulate(board, slot, arm, observe_window=callback)` calls the callback with the exact actor view, live policy and the pre-dispatch offer record. Keep that callback read-only when reproducing trajectories.

## Case fields

The ordinary action history and submitted trade terms feed a SHA-256 prefix digest at each proposal. Every window includes its turn, pre-offer named vertex and remaining planned road edges, protected price, sent offer, fallback price if applicable, elapsed milliseconds, and the actual reply if sent. An offer is encoded as recipient seat, give vector and receive vector. Resources are wood, brick, sheep, wheat and ore. Seats are zero-based in the machine records. Refusals remain visible to subsequent players. Win comparisons include all intervening policy differences after a first divergence.

Each run retains all 16 setup decisions, the two target/remaining-route pairs immediately after the focal player's setup road choices, every subsequent focal paid build, and all common-turn rolls. The first paid action during the same turn after an accepted offer is also attached to its window. A paid road advances the pre-offer plan when its edge is the first remaining planned edge. To measure subsequent completion, join later paid settlements to that window's named vertex. An empty target after the first setup road is recorded as null. The first-target settlement turn records its paid settlement only. Setup vertices are available separately to check immediate claims by a later setup placement.

## Timing identical public inputs

A supplemental timing pass selected one rotating seat from each of the 16 development boards, balanced within both pools. At each of its 274 proposal windows the three price methods ran on the very same public view and warmed v7 memory. Each method ran once to warm its calculations, then three times in rotating order. The median of those three times entered the distribution. All 16 traces and winners still matched the uninstrumented candidate game. The run shared the eight-core machine with the primary gameplay workers and concurrent development work.

Across all 274 windows, median / p95 milliseconds were 0.17 / 3.84 for protected pricing, 0.45 / 4.01 for learned pricing, and 0.58 / 4.86 for the candidate. On the 91 windows with a guarded learned fallback the corresponding figures were 0.16 / 0.47, 0.55 / 2.13 and 0.87 / 2.54. These measurements use warm inputs and are supplemental to actual proposal wall times in the prospective complete games. Reproduce with `.venv/bin/python "$study/games/common_latency.py"` after collecting development cases. Elapsed time depends on host load. [Timing script](common_latency.py) · [Per-window measurements](development/common-latency.json)

## Terminal archives

| Panel | Boards | Games per policy | Complete policy games | SHA-256 prefix |
| --- | ---: | ---: | ---: | --- |
| [Smoke cases](smoke/cases.jsonl.gz) | 1 | 4 | 12 | `c353d9b8e352f9c9` |
| [Development cases](development/cases.jsonl.gz) | 16 | 64 | 192 | `f3eaeae6466eab9c` |
| [Pilot cases](pilot/cases.jsonl.gz) | 16 | 64 | 192 | `d046078b6a478657` |
| [Confirmation cases](confirmation/cases.jsonl.gz) | 384 | 1,536 | 4,608 | `047fd5a0247d2c00` |

The published case archives cover 5,004 terminal policy games. The sole primary confirmation endpoint uses the 384-board block. [Independent whole-board verification](../analysis/confirmation-verification.json)
