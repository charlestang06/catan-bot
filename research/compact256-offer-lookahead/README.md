# Compact256 offer terms and build comparison

The Colonist V13 adapter uses this native worker when it finds the verified offer-search installation alongside the released Compact256 package. The normal `--play --policy v13` command picks it up when a new worker starts.

`worker.patch` targets the release build tree with the factored Metal trade evaluator, based on Lanzenbrecher revision `c78a3b38e5ab7506fbc8733fdfb5621e9b3ed81c`. Apply it from the prepared native source root. Build OpenSeat in Release with .NET SDK 10.0.404, the release's existing model assets, and the compiler flags below.

```sh
dotnet build OpenSeat/OpenSeat.csproj -c Release -o ./offer-build \
  -p:DownloadStateValueNet=false -p:DebugType=None \
  -p:StateValueNetModelPath="$COLONIST_COMPACT256_PACKAGE/weights/full-gptq4-g128.onnx" \
  -p:PathMap="$PWD=/_/compact256"
uv run --project /path/to/catan-bot python -m catan_bot.adapters.colonist.offer_worker \
  "$COLONIST_COMPACT256_PACKAGE" "$PWD/offer-build"
```

Run the installer with the repository's Python environment. It verifies the two DLLs and their matching runtime before publishing the new sibling installation. The live adapter sends the browser's eligible seats and exact attempted terms so the worker can exclude repeat offers before ranking them. The adapter then posts the selected payment and receipt as returned.

The replay sends three variants through the same experimental binary.

- **Native** uses the existing offer search and may propose three cards per side.
- **Exact terms** caps the candidates at two cards per side before the model scores them. This matches the existing browser limit on the displayed offer.
- **Compare builds** also rescores up to four offers using the same sampled hands. It compares the best of holding or making one immediate legal road, settlement, or city with the equivalent choices after a trade. A rejection keeps the original options. Seller behavior uses the native acceptance model or its existing acceptance rule. This comparison leaves the model weights unchanged.

Run against a local Colonist JSONL containing `native_request` records. The decision is the `n` field in the native request.

```sh
uv run python research/compact256-offer-lookahead/replay.py \
  /path/to/staged-worker /path/to/colonist-replay.jsonl 8 --repeat 20
```

The harness repeats the recorded request prefix for each timed decision and drops the first pass. Timings include the native request round trip. Positions belong to one recorded game. They can establish what this worker chooses on those inputs and give position-specific latency, while win rate and typical live latency require a broader evaluation.

## Development replay at 256 visits

Match `#rule9175`, native decisions 5, 8 and 12. Every measured repeat of a variant returned the same action on each position. Times are median milliseconds, with p95 in parentheses.

| Position | Repeats per variant | Native | Exact terms | Compare builds |
| --- | ---: | --- | --- | --- |
| Version 20, legal road | 12 | Offer, 17.82 (20.30) | Same offer, 16.44 (19.59) | Same offer, 50.98 (57.74) |
| Version 60, funded city | 20 | Offer three ore, 10.20 (19.49) | Build city, 67.94 (77.41) | Build city, 64.16 (72.25) |
| Version 97, funded city | 12 | Offer two ore for three cards, 13.02 (21.18) | Offer two ore for two cards, 10.23 (18.45) | Build city, 74.23 (81.85) |

On version 60, evaluating exact terms was enough to choose the city. The worker then ran an ordinary move search where native returned an offer, so the round-trip increase includes that search. On version 97, the explicit comparison changed the decision even after restricting the offer sizes. On version 20, it preserved the offer despite an available build.

The installed worker returned the same choices at 512 visits. Across eight warm replays per variant, the median round trip with build comparison was 63 ms on version 20, 118 ms on version 60, and 127 ms on version 97. The corresponding native medians were 18 ms, 11 ms, and 16 ms. Replaying version 20 with the original trade marked attempted produced a road instead of repeating the offer.
