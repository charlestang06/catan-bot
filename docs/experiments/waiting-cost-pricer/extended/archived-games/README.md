# Applying the released pricer to previously played whole games

**Priced v8 and stock v8 each won 234 of 768 historical boards.** The pricer turned two losses into wins and two wins into losses. Its paired gain was 0.00 percentage points (95% interval −0.52 to +0.52). Both policies also had the same win count in each opponent field. The earlier recovery rule won 237 and unconditional card-first won 232. [Whole-board estimates, changed outcomes and trace receipts](results.json)

| Historical panel | Boards | Eligible decisions | Bought card | Stock wins | Priced wins | Paired change, percentage points (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier screen | 256 | 104 | 5 | 72 | 73 | +0.39 (0.00 to +1.17) |
| Earlier confirmation | 512 | 234 | 11 | 162 | 161 | −0.20 (−0.98 to +0.39) |
| All, three v8 opponents | 384 | 157 | 7 | 90 | 90 | 0.00 (−0.78 to +0.78) |
| All, mixed opponents | 384 | 181 | 9 | 144 | 144 | 0.00 (−0.78 to +0.78) |

The pricer changed 16 of 338 eligible purchases, or 2.1% of all 768 games. Each override depended on the Knight contribution to the weighted card-line advantage. Replacing its conditional value with the settlement score would have put each of the 16 below the purchase threshold. The focal player eventually recovered the exact site in 13 games and secured it by the second own turn in ten. [Earlier screen quotes](screen-menus.jsonl.gz) · [Earlier confirmation quotes](confirmation-menus.jsonl.gz)

The site outcomes alone would give the wrong impression on all four winner changes.

| Board and field | Original target | Result after buying the card, compared with settling |
| --- | --- | --- |
| 999341144, peers | Vertex 29 on turn 66 | Seat 0 won with the vertex still open. Settling immediately finished on nine points. |
| 999342379, mixed | Vertex 24 on turn 63 | Seat 1 settled neighboring vertex 53 on its next own turn and won. Settling 24 immediately finished on nine points. |
| 999342033, mixed | Vertex 52 on turn 30 | Seat 0 recovered 52 on its next own turn and finished on eight points. Settling immediately won. |
| 999342358, peers | Vertex 9 on turn 49 | Seat 3 recovered 9 five own turns later and finished on seven points. Settling immediately won. |

These examples each share one chance tape across purchase orders. The independent position experiment repeats each order over several futures. [Original historical outcomes](../../../v8-conditional-settlement/arena/README.md) · [Fresh position comparison](../positions/README.md)

The previous [site-recovery arena](../../../v8-conditional-settlement/arena/README.md) played both possible branches of a single purchase decision. From each original deal it ran v8 settling as usual, a policy buying the first eligible card, and a policy buying that card only when it expected to recover the site. After the first opportunity all arms played ordinary v8. The released waiting-cost pricer can make a different first choice and then also resumes ordinary v8. A waiting-cost choice therefore identifies a complete archived branch, including later trading and rival responses. This comparison reuses the 256 earlier screen boards and 512 earlier confirmation boards. They had already informed work on settlement purchases. [Protocol](PROTOCOL.md)

## Reproduction and checks

For all 338 eligible boards, rebuild the game from its original layout, seat, opponent lineup and chance tape up to the first waiting-cost decision. The released integrated planner carries its private planning memory from setup and receives only its normal public observation. Check that its legal card and settlement moves match the first divergence recorded between the historical arms. Also verify the original deck hash, roll prefix, previous focal purchases, hand, turn, version, focal and visible rival scores, funding state, and prior settlement target. The reconstructed view must reproduce every recorded field of the earlier safety forecast. Preserve a digest of the observation alongside the new quote.

**48 integrated end-to-end replays matched the selected archived arm exactly.** They comprised all 16 card substitutions, 16 retained settlements and 16 ineligible controls. The controls cover both opponent fields and all four focal seats in each stage. The checks include the final action-and-offer trace hash, victory points at all four seats, winner, turn, dice, purchases, deck and counts of trades. In every historical game without an opportunity all three original branches already have identical base records. Each interval resamples all four seats and both opponent fields while preserving their counts within each stage. [Source and rescorer](profile.py)

Run these commands from the repository root.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
script=docs/experiments/waiting-cost-pricer/extended/archived-games/profile.py
.venv/bin/python "$script" roots --stage screen
.venv/bin/python "$script" roots --stage confirmation
.venv/bin/python "$script" finish
.venv/bin/python "$script" verify
```
