# Native Compact256 release benchmark

V12 selects the native Compact256 player with fair search, a 256-visit budget, and its own trading policy. The benchmark compared it with V11 posterior counters, the price ladder shipped in V10.0.0, and the pinned V9 discard-value player. Native Compact256 earned more wins in all three fields. The V10 comparison leaves the size and direction of its advantage uncertain.

| Other three players | Native wins | Same-seat control wins | Wins gained / reversed | Paired win-rate difference (95% interval) | Mean place, native / control |
| --- | ---: | ---: | ---: | ---: | ---: |
| V11 posterior counters | 27/64 | 15/64 | 19 / 7 | +18.8 pp [+7.8, +31.3] | 2.05 / 2.55 |
| V10 price ladder | 28/64 | 23/64 | 14 / 9 | +7.8 pp [−3.1, +20.3] | 2.16 / 2.41 |
| V9 discard value | 37/64 | 17/64 | 25 / 5 | +31.3 pp [+15.6, +46.9] | 1.77 / 2.31 |

Each policy played 16 independent boards from all four seats in its field. The other three players stayed fixed within each pair. All 448 games finished within the 4,000-step cap, including 64 V11-field games for the original Compact256 with V11 pricing. The three fields used disjoint boards. Each field estimates the effect of replacing a single player against that particular lineup. The 95% intervals use 30,000 paired draws of whole boards, preserving the four seats together.

## Trading and timing

The production simulator allowed up to three invitations per turn and collected replies clockwise. Each player could observe revised prices, bank counts, and completed discard baskets. Against V11, native Compact256 paid 139 incoming counteroffers and other buyers paid 190 of its counters. V9 and V10 settle original prices and cannot pay revised terms. Against those opponents, all 880 V9-field trades and 849 V10-field trades involving Compact256 settled at their original price.

| Other three players | Native opening p95 | Native ordinary move p95 | Native bidding through next move p95 |
| --- | ---: | ---: | ---: |
| V11 posterior counters | 126.3 ms | 67.7 ms | 115.4 ms |
| V10 price ladder | 128.3 ms | 69.5 ms | 126.7 ms |
| V9 discard value | 128.8 ms | 68.6 ms | 121.2 ms |

These timings measure the warm focal player on Apple Silicon. Bidding through the next move includes time spent on refused offers and excludes opponents' thinking time. Native met the 250 ms opening and 100 ms ordinary-move targets. It exceeded the 100 ms bidding-through-move target in all three fields.

V11 pricing with native physical search won 23/64 on the V11 boards. Its paired difference against native was −6.3 percentage points [−25.0, +12.5]. Its bidding-through-move p95 was 73.7 ms on those boards. The V12 release baseline uses native pricing.

See [Compact256 pricing experiments](PRICING.md) for the independent supplier-routing comparison and transfer pilots.

## Worker checks

The recorded native searches used 256 iterations each. The V10 games had no fallbacks or replica corrections. Two V11 games each needed one correction for a public bank shortage. Excluding both pairs leaves a native win advantage of +17.7 percentage points [+6.3, +30.6]. Against V9, two games each used a legal fallback and a third needed a public bank correction. Excluding all three preserves a 35–15 lead over V9 on 61 pairs. No worker lost its replica, rebuilt it, or requested a resynchronization in these fields.

V9 met the predeclared strength criteria for the two legacy comparisons, including the exact board sign-flip threshold of 0.025. The two-sided p-values were 0.00342 against V9 and 0.3125 against V10.

## Search depth logging

Apply [the depth patch](search-depth.patch) to the Compact256 native worker
source and rebuild `OpenSeat/OpenSeat.csproj` with the worker's normal Release
build. Instrumented Open Seat decisions include a `search_depth` object with
`visits`, `max_turns`, `mean_turns`, `max_actions`, and `mean_actions`. Depth
is measured from the current root to each selected leaf. An end-turn action
counts toward both turn and action depth. A roll or trade reply counts toward
action depth only. Decisions without tree search omit the object.

For a release, package the rebuilt worker and update the expected manifest
pin in the evaluator. The Colonist archive already preserves the full
native reply and can export these records with `archive PATH --search-depth`.

## Verify the results

A separate end-to-end check ran the tagged desktop bridge with four V12 workers under JSettlers 2.6.10. Seat 0 reached ten points in 620 actions. All 43 paid trades reconciled with the four wallets, including 23 purchases at a counteroffer price. The table announced all 51 counters and four completed discards. Every worker used 256 visits per search, with zero fallbacks, forced turns, record gaps, or replica corrections. This game checks desktop compatibility. [Desktop receipt](desktop-receipt.json) · [Compressed referee replay](desktop-game.jsonl.gz)

The [qualification archive](https://github.com/charlestang06/colonist-rl/releases/download/v12.0.0/qualification.zip) contains the three original manifests, result indexes, analyses, and the 112 checksummed four-game blocks they reference. The manifests record the evaluated source fingerprint, model, upstream revision, bridge, referee, opponents, market settings, and seeds. The archive contains evaluation data only. Its SHA-256 is `34f4417b2163ca4a4efb58f1066e2a49c65e84d71fd0fffb03a7547ae4c75cd9`.

From a checkout with the project dependencies installed, run the [verification script](verify.py) to check the archive, recount the outcomes, and reproduce every paired win interval.

```sh
PYTHONPATH=src python docs/experiments/v12-release/verify.py
```

Download the qualification archive and recount the frozen panels with
`uv run python docs/experiments/v12-release/verify.py /path/to/qualification.zip`.
