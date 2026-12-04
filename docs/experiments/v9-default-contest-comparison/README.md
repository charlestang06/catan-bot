# Should learned settlement priority become the V9 default?

In the earlier classic V9 study, the learned selector claimed two more contested sites, changed two games, and won the same 19 of 64 paired assignments as its comparator. This comparison froze production V9 at commit `b4551f7e`, with robber forecasting, neural spending and direct multi-offer pricing. Both arms used that release's discard policy. The value-based discard default was merged later. [Earlier settlement study](../v9-learned-contests/README.md) · [Subsequent discard release](../v9-discards/confirmation/README.md)

The two panels use 48 fresh boards in total. Each board rotates the focal bot through all four seats, with the incumbent and challenger facing the same opponents and chance streams. A paired win gained means the challenger won a board and seat where the incumbent lost. [Frozen protocol](PROTOCOL.md) · [Source and weight digests](freeze.json) · [Human-proxy manifest](human-proxy.json) · [All-V9 manifest](all-v9.json)

## Results

Every game resolved. Production V9 won 49 of 192 assignments and the learned selector won 48. The challenger gained zero wins, lost one, and missed the prespecified promotion criteria. Its win-rate difference was −0.52 percentage points (95% paired board-bootstrap interval −1.56 to 0.00).

| Opponents | Paired assignments | Production wins | Challenger wins | Wins gained / lost |
| --- | ---: | ---: | ---: | ---: |
| Human tournament proxy and two V9s | 96 | 24 | 23 | 0 / 1 |
| Three V9s | 96 | 25 | 25 | 0 / 0 |

The selector changed decisions in four games and increased contested settlements from 77 to 80. On board 963584405, seat 1, its road purchase displaced a development card. That game went from a 10-point win to a 7-point loss. Mean decision latency was 27.6 ms for production and 22.6 ms for the challenger. The median of game-level p95 latencies was 100.6 and 85.0 ms respectively. Both measurements include concurrent runner load. [Full paired results](results.json) · [Verified game records](game-receipts.zip)

The [policy snapshot](frozen-policies.zip) contains the released source, the exact comparison source, the weights and the frozen manifests. Its SHA-256 is `dc5264efd5c209c06b32fc0cf93b01a57761662cb41f4ef8d1ea28d91331c9b9`.

The subsequent training round learned from matched terminal outcomes after competing purchases. It tied production V9 on 128 new paired assignments. [Paired-outcome training study](../v9-contest-win-training/README.md)

## Running the comparison

The base is Git commit `b4551f7e8421a095224d979d00595d36d64cb3e4`. In a clean checkout of that commit, apply [the research patch](candidate.patch) with `git apply`. Put this study directory under `docs/experiments/` in that checkout. The patch registers the challenger with the shared evaluator and includes its integration tests. Both players share trade pricing, neural economic weights, robber forecasting and chance streams. The challenger also uses the frozen settlement-risk weights.

```sh
export PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export PYTHONPATH="$PWD/src"
.venv/bin/python -m pytest -q tests/test_v9_learned_contest.py
for field in human-proxy all-v9; do
  .venv/bin/python -m colonist_rl.v9_research \
    --manifest "docs/experiments/v9-default-contest-comparison/$field.json" \
    --output "runs/v9-default-contest-comparison/$field" \
    --cache runs/research-cache --workers 6
done
.venv/bin/python docs/experiments/v9-default-contest-comparison/analyze.py \
  runs/v9-default-contest-comparison runs/research-cache /tmp/default-contest-results.json
```
