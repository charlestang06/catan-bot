# Compact256 pricing experiments

The supplier review improved measured trading speed and card balance. Its win interval against native Compact256 includes both gains and losses. Native Compact256 remains the V12 release baseline. [Original V12 benchmark](README.md)

## V11 buying with a native supplier review

The earlier full crossover used Compact256 for physical moves and V11 posterior pricing for every trade decision. On its independent V11 boards, the crossover made 637 paid sales and lost 90 net cards on those sales. Native made 454 and lost four. The supplier-routing study kept the V11 buyer and tested two ways to change off-turn replies.

- **Native supplier.** Use Compact256 for every incoming offer.
- **Card-loss review.** Begin with V11's final reply, including any counteroffer. If a proposed exchange would pay out more cards than it receives, ask Compact256 and take its reply. Other replies follow V11. The native review can still accept a net card loss if its pricing favors the exchange.

Both variants retain the same native setup and move search and V11's trade-related Year of Plenty continuation. On four development boards, the review won 7/16. Native and full V11 pricing each won 6/16. The always-native supplier won 4/16. The registered selection rule advanced the review.

### Independent confirmation against V11

Each policy played all four seats on the same 16 fresh boards against three V11 posterior players. All 192 games resolved.

| Focal pricing | Wins | Mean place | Opening p95 | Ordinary p95 | Seller reply p95 | Bid through next move p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native Compact256 | 24/64 | 2.203 | 133.87 ms | 75.70 ms | 89.95 ms | 119.17 ms |
| Full V11 pricing | 23/64 | 2.234 | 128.49 ms | 82.34 ms | 1.74 ms | 87.33 ms |
| Card-loss review | 28/64 | 2.047 | 127.01 ms | 84.22 ms | 55.64 ms | 92.77 ms |

The review gained 15 wins and reversed 11 against native, a paired gain of **+6.25 percentage points** with a 95% whole-board interval of **−14.06 to +25.00** and exact two-sided p = 0.6514. Its mean-place difference was −0.156 [−0.531, +0.227]. Against full V11 pricing, it gained nine wins and reversed four, for +7.81 percentage points [−0.04, +15.63] and p = 0.1797.

The review met its 250 ms opening and 100 ms ordinary and bidding targets. Its cold startup p95 was 575.94 ms, compared with 602.15 ms for native and 579.47 ms for full V11 pricing. It also paid 260 incoming counters and sold on 248 of its own counters. Its win interval and exact test missed the registered superiority criteria. Two review games recorded one fallback each. On 62 healthy pairs, the review's lead over native was +4.84 percentage points [−14.29, +23.81]. Omitting games with routine patches as well leaves a 24–23 lead on 59 pairs, or +1.69 percentage points [−16.95, +20.97].

The review changed 382 of 442 replies referred to native. Its 522 paid sales gained 74 net cards. Full V11 pricing made 643 paid sales and lost 61 net cards, while native made 406 and lost six. Timings measure warm focal-policy work on the Apple M3. Bidding includes refused offers through the next move and excludes rival thinking time.

### Transfer pilots

| Other three players | Native | Full V11 pricing | Card-loss review | Review vs native (95% interval) | Review vs full pricing (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| V10 price ladder | 5/16 | 8/16 | 6/16 | +6.25 pp [−31.25, +25.00] | −12.50 pp [−37.50, +12.50] |
| V9 discard value | 9/16 | 8/16 | 7/16 | −12.50 pp [−56.25, +18.75] | −6.25 pp [−18.75, 0.00] |

Each pilot used four fresh boards and resolved all 48 games. Every paid trade settled at its original price. The review’s bidding p95 was 79.93 ms against V10 and 89.01 ms against V9. One full-pricing worker recorded a fallback against V10. All other pilot workers finished without a fallback or a replica patch.

## A V11 bid before ending the turn

The second study kept native buying, selling, deal selection, and physical moves. When native made no offer and planned to end its turn, it allowed V11 one chance to propose a price that would directly fund an otherwise unaffordable city or settlement. After payment, native still chose what to build. The experiment ran on four fresh boards against three V11 posterior opponents under the same public market rules.

All 32 games resolved. The rescue won **6/16** versus native's **7/16**, with zero gains and one reversal. The paired difference was −6.25 percentage points [−18.75, 0.00], and exact two-sided p was 1.0. Mean place was 2.406 for rescue and 2.281 for native. Both arms recorded a fallback in the same assignment. The 15 healthy pairs showed a −6.67 percentage-point difference [−18.75, 0.00]. Neither arm recorded a routine patch.

V11 checked 157 eligible positions, posted four bids, and saw all four close unpaid. The advancement gate required at least two completed rescue trades followed by a same-turn city or settlement, and at least as many wins as native. The study stopped at development. The reserved 12 confirmation boards remained unused.

| Focal policy | Opening p95 | Ordinary p95 | Seller reply p95 | Bid through next move p95 | Cold startup p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native Compact256 | 122.54 ms | 71.12 ms | 86.95 ms | 110.97 ms | 535.16 ms |
| Rescue bid | 121.85 ms | 70.51 ms | 84.80 ms | 111.18 ms | 475.24 ms |

## V11 review of native trades

Both variants keep Compact256 for bidding and physical moves. The buyer can pass on a counteroffer that native would pay when it costs more cards than the buyer gets and V11 would decline. It keeps payments that secure a finish, open a scoring move or newly fund a development card. The seller can decline a native acceptance when V11 also declines and every buyer hand consistent with public information gains more immediate scoring potential than the seller. It accounts for the buyer’s bank and port exchanges.

Each focal policy played all four seats against one native V12 and two V11 posterior opponents. Both seller variants advanced from the first 12 boards. Neither qualified on the next 16. The repeat required two extra wins against each release and at least six distinct turns with a verified seller refusal. The seller alone changed five turns and the combined player changed four.

| Focal policy | First 12 boards | Fresh 16 boards | Repeat bid through next move, p95 |
| --- | ---: | ---: | ---: |
| Native V12 | 14/48 | 19/64 | 127.3 ms |
| Posterior V11 | 15/48 | 12/64 | 12.7 ms |
| Buyer review | 14/48 | 20/64 | 128.9 ms |
| Seller review | 15/48 | 18/64 | 128.4 ms |
| Both reviews | 15/48 | 19/64 | 129.7 ms |

The combined player gained two wins and lost two against V12 on the repeat. Its paired win-rate difference was 0 percentage points (95% whole-board interval −6.25 to +6.25). The seller alone lost one win, a difference of −1.56 points (−4.69 to 0). Against V11 the differences were +10.94 points for the combined player (−3.13 to +23.44) and +9.38 for the seller (−4.69 to +23.44). All 560 games across the two screens finished. Seven game rows contained a fallback and four contained a replica patch. The strict repeat comparisons kept the same direction. [First screen and verifier](../v13-pricing/w6-screen-one.zip) · [Repeat games and verifier](../v13-pricing/w6-screen-two.zip)

Across nine mixed-table development stages on 112 boards, native V12 won 153/448 and V11 won 112/448. The paired gap was +9.15 percentage points (+4.02 to +14.29), with +8.10 points (+2.98 to +13.38) on 432 strict pairs without a patch. These intervals resample whole boards within each development stage. Native pricing remains the V12 baseline. [First 96 boards](../v13-pricing/w6-screen-one-supplements.zip) · [112-board results and regrade](../v13-pricing/w6-repeat-supplements.zip)

## Verify the results

The [supplier-routing data](pricing-supplier-results.json.gz) contains the original checksummed registrations and result indexes, plus projected per-seat endpoints, worker health, trade counts, and timing samples. Each projected block records the original block checksum. The projection covers all 352 games. You can recalculate the board bootstrap, exact sign-flip test, healthy subsets, and timing percentiles using NumPy. The data file’s SHA-256 is `5c4e7ca5f8ea90212d5612bc9631ec340ea3102c3b13859658412ebbe18320ce`.

```sh
python docs/experiments/v12-release/verify_pricing.py
```

The [supplier-routing patch](supplier-routing.patch) shows the exact first-party changes from the preceding frozen evaluator `d90ddae0047a7954533a7e6174e30d27d64c4f910b92577d6f2a8d95697e6be4` to `ce70129c11cd6b8677eae345703c04d62aa5e8aadb692e170285c02f239e65af`. It covers the policy, evaluator routing, and runtime binding. The portable data contain game measurements and fingerprints. The evaluated worker and models use separate authorized installations.

The [rescue source patch](scoring-rescue.patch) shows the two first-party source changes from the supplier experiment's evaluator to `cf32e6ef75f21c219ffe178684d884b7324460fc899b88e6d675b35cc0dba5be`. The [rescue data](pricing-rescue-results.json.gz) contain the separate enrollment, projected receipts for 32 games, promotion gate, and original checksums. The data file’s SHA-256 is `2a0331828017631efa037feef74a4d68ae208015abc0e0fe9dc98581f4fb821c`.
