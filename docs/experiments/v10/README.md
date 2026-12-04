# V10 research prerelease

Combined V10 won **16 of 48** paired seat assignments. Pinned V9 won **22 of 48**. V10 gained four wins and lost ten, a difference of **−12.5 percentage points** across the three equally weighted benchmark fields. The descriptive 95% stratified board-bootstrap interval was −20.8 to 0.0 points, and the two-sided board sign-flip diagnostic was 0.156. All 96 confirmation games finished. This original release is available as `v10-stock-hands`. Current `v10` uses improved hand estimates for outgoing offers. [Hand-estimate comparison](../v10-forecast-only/README.md) V9 remains the default and the frozen benchmarking reference. [Frozen protocol and gate](PROTOCOL.md) · [Numerical results](summary.json)

| Fresh confirmation field | V9 wins / 16 | V10 wins / 16 | V10 gains / losses |
| --- | ---: | ---: | ---: |
| Three pinned V9 opponents | 8 | 4 | 2 / 6 |
| Mixed policies | 8 | 6 | 1 / 3 |
| Tournament-trained proxy and two pinned V9s | 6 | 6 | 1 / 1 |

The frozen sample comprises four physical layouts per field, rotated through all four seats. Individual field estimates are imprecise. The human-style field uses a simulated opponent.

## What changed in play

| Measure on fresh confirmation games | Pinned V9 | Combined V10 |
| --- | ---: | ---: |
| Cards paid / cards acquired by focal proposer | 608 / 467 | 507 / 432 |
| Price per acquired card | 1.302 | 1.174 |
| Deal turns followed by a paid purchase on the same turn | 214 / 370 (57.8%) | 223 / 346 (64.5%) |
| Mean final victory points | 8.17 | 7.81 |
| Games with a focal city | 35 / 48 | 39 / 48 |
| First city, mean global turn among games with a city | 37.1 | 42.2 |
| Decision latency, median game p95 | 43.95 ms | 33.62 ms |
| Outgoing quote evaluation latency, median game p95 | 15.53 ms | 14.11 ms |

V10 paid **9.9% fewer cards per acquired card** across its own settled proposals. An exploratory paired bootstrap, resampling whole boards within fields, puts the difference at −0.165 to −0.093 cards paid per card acquired. V10 acquired fewer cards in total. A later purchase counts regardless of which cards funded it. Wall times include the load and positions encountered in each game.

- **Trading.** V10 evaluates up to three offers, compares alternatives after a refusal, and prices a second deal with a different seller. The seller can reconsider a rejection if the proposer can use a bank or port to fund the same point purchase and accepting unlocks a new point build for the seller. V10 changed 498 of 1,289 outgoing evaluations with an incumbent proposal. None of 861 eligible seller rejections changed. In the separate 54-case city probe it paid 1.34 cards per ore versus 1.64 for direct pricing, while completing 40 cities versus 41. [Trade mechanisms and scenarios](../v10-trade/README.md)
- **Opening.** The market model reranks the neural opener’s three best second settlements by early purchase access and plausible one-for-one exchanges. It changed eight second picks in 48 confirmation assignments. Across 96 separate opening positions, the market and economy controls differed on nine. Projected solo city access rose 1.02 points with the market model and 3.53 with the economy control versus V9. [Opening study](../v10-opening/README.md)
- **Endgame.** The race model scores plausible first finishes over the next table rotation. A controlled nine-point example changed from waiting to buying a development card when an intervening rival could otherwise finish. The combined policy registered zero endgame overrides in confirmation. This pilot establishes the mechanism in a constructed position and leaves its benefit in full games unmeasured. [Race model, control and limitations](../v10-race/README.md)

## Development

All 96 games on three mixed-field development boards finished. Out of 12 seat assignments per arm, pinned V9, the race and solo-race arms, cheap-first pricing, and both opening arms each won five. Contingent trading alone and all three interventions together each won seven. The combined and trade-only arms changed the same outgoing decisions on these boards. The development results and the secondary metrics above did not meet the full-game promotion criterion. [Development manifest](manifests/development.json) · [Paired results](records/development/results.json)

After seeing the confirmation result, we ran a separate diagnostic on three unused strong-field boards. V9 and trading alone each won 4/12. The market opening alone and the combined agent each won 5/12. The combined player gained one win relative to trading alone and lost none. All 48 games resolved. This small follow-up shows that the opening can change winners and that the trading win gain seen in mixed-field development did not repeat here. It is excluded from the primary estimate and release decision. [Follow-up manifest](manifests/followup.json) · [Follow-up results](records/followup/results.json)

## Play and reproduce

To play the policy measured here, use `uv run colonist-rl simulate --candidate v10-stock-hands --baseline v9-discard-value --games 4`, or launch desktop Practice with `./integrations/jsettlers/play.sh --v10-stock-hands`. Four independent V10 workers completed a 56-turn JSettlers2 game with 24 settled player trades and zero worker fallbacks. [Native receipt and replay](native/README.md)

The policy source is frozen in commit `6717f23`. One mixed board replayed with the unmodified reference tag matched all four focal seats on every pre-existing non-timing game field. The archived full-game records include one digest-checked block per arm and board, with all four seats. [Reference replay](reference-check.json) · [Input manifests](manifests/) · [Bound sources and runner results](records/) · [Game cache](cache.tar.gz)

From the repository root, reproduce the statistics from the archived game receipts with the project environment installed.

```sh
mkdir -p runs/v10-receipts
tar -xzf docs/experiments/v10/cache.tar.gz -C runs/v10-receipts
uv run python docs/experiments/v10/analyze.py runs/v10-receipts
```

To replay the original panel, run the frozen `6717f23` package with a fresh output directory. An empty cache recomputes all games. Use the same environment and archived cache to verify a cached replay.

```sh
mkdir -p runs/v10-replay/frozen
git archive 6717f23 src pyproject.toml | tar -x -C runs/v10-replay/frozen
PYTHONPATH=runs/v10-replay/frozen/src PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run python -m colonist_rl.v9_research \
  --manifest docs/experiments/v10/manifests/strong.json \
  --output runs/v10-replay/strong --cache runs/v10-receipts --workers 2
```
