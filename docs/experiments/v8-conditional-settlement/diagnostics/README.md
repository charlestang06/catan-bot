# What does each purchase add?

The two registered indicators use only information available before buying. The Knight indicator asks whether holding and eventually playing one additional Knight could newly overtake the visible Largest Army holder or earn the first award. The port indicator asks whether building the exact settlement would lower the player's exchange rate for at least one resource. A new Knight has to be drawn and played on a later turn. A rival can raise the award threshold while the focal player waits. The port's rate takes effect when the settlement is built. [Definitions and sampling plan](PROTOCOL.md)

## Wins at the competing purchase

The 128-board fork screen yielded 56 positions where v8 chose a legal settlement over a legal card. Each row below compares the same two first purchases under eight fresh paired futures per position. The Knight and port sections are separate groupings of those same 56 boards. [Matched position journal](../forks/boards.jsonl.gz) · [Per-board indicators, wins and intervals](strata-summary.json)

| Pre-purchase condition | Boards | Paired futures | Settlement wins | Card wins | Wins gained / lost by card | Card minus settlement, percentage points (95% board interval) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One extra Knight could newly reach the visible award | 4 | 32 | 17 | 14 | 4 / 7 | −9.38 (−31.25 to +12.50) |
| All other Knight positions | 52 | 416 | 162 | 133 | 40 / 69 | −6.97 (−10.82 to −3.13) |
| Settlement improves at least one maritime rate | 21 | 168 | 49 | 46 | 17 / 20 | −1.79 (−7.74 to +4.17) |
| Settlement gives no better maritime rate | 35 | 280 | 130 | 101 | 27 / 56 | −10.36 (−15.36 to −5.36) |

The immediate award opportunity occurred on just four boards. Those data support a broad range of effects from buying the blind card. The settlement advantage was larger in the group where the site offered no new exchange rate. The two groups can also differ in production, hand and opponents, so this comparison cannot attribute the difference to the port. Each interval resamples independent starting boards within its group. The eight futures from a single board remain together.

## Decision time

On the 20 previously archived eligible purchase positions, the selective rule changed 16 stock actions. Across 320 timed calls per arm, stock took a median 8.93 ms and p95 61.27 ms. The selective policy took a median 10.44 ms and p95 45.72 ms. **Paired additional time was 0.231 ms at the median and 32.23 ms at p95.** Each comparison used one view, a warmed process cache, a fresh policy and alternating arm order. All 640 timed calls returned their expected legal action. The machine was running other experiments concurrently, so the upper percentiles include scheduling noise. [Raw timing samples](latency-samples.json.gz) · [Scored times](latency-summary.json)

From the repository root, rescore the checked-in journals with these commands.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/v8-conditional-settlement/diagnostics/strata.py score
.venv/bin/python docs/experiments/v8-conditional-settlement/diagnostics/latency.py score
```
