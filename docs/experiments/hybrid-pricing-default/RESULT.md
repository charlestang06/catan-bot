# Priced planner offers on the hybrid opponent pool

**December 2, 2026. Enable finish-protected priced offers by default for the named planner in public games with domestic trading.** Across 96 fresh boards and all four seats, it won 39 more games than the same planner with outgoing offers disabled. The 10.16 percentage point gain cleared the prespecified three-point threshold and the lower bound of the 95% paired interval was positive. The previous one-for-one proposer won five more games than pricing on this pool. Their interval spans gains for either proposer. Earlier Knight-enabled testing favored pricing across planner and specialist tables. [Frozen design](protocol.json) · [Earlier priced comparison](../protected-price-confirmation/knight-crossed/RESULT.md)

| Focal proposer | Wins / games | Win rate | Offers accepted / sent | Accepted offers followed by a same-turn city or settlement |
|---|---:|---:|---:|---:|
| Outgoing offers disabled | 131/384 | 34.11% | 0/0 | 0 |
| Legacy one-for-one | 175/384 | 45.57% | 581/713 | 579 |
| Finish-protected pricing | 170/384 | 44.27% | 835/1,126 | 835 |

| Paired comparison | Wins gained | Wins lost | Net win-rate change, 95% whole-board interval |
|---|---:|---:|---:|
| Priced versus disabled | 73 | 34 | +10.16 pp [+4.69, +15.63] |
| Priced versus one-for-one | 40 | 45 | −1.30 pp [−5.73, +3.13] |
| One-for-one versus disabled | 71 | 27 | +11.46 pp [+6.51, +16.41] |

Against disabled offers, pricing added 6, 16, 7 and 10 wins in focal seats 0 through 3. The heuristic accepted 301/413 priced offers, the ore–wheat–sheep specialist accepted 278/382, and the port specialist accepted 256/331. The planner offered two cards 502 times. Median and p95 focal offer-dispatch times were 0.287 and 11.970 ms with pricing and 0.145 and 3.201 ms with one-for-one offers. Ordinary focal decision medians were 0.440 ms with pricing and 0.455 ms with outgoing offers disabled. These are concurrent wall-clock timings. [Results and latency](panel.json)

On board 824106004, seat 3 traded two sheep for wheat with the port specialist, immediately built settlement 46, and won a game it lost with outgoing offers disabled. On board 824106008, seat 0 traded sheep and ore for wood with the ore–wheat–sheep specialist, immediately built settlement 13, and lost a game it won with outgoing offers disabled. Both were the focal player's first outgoing offer. Later moves also contributed to the final outcomes. [Game and offer journal](panel.jsonl.gz)

## Gameplay and reproduction

Each of the 384 matched assignments independently played all three arms to termination. The table rotated its normal heuristic, ore–wheat–sheep and port opponents. All responded using their existing policies. The heuristic could initiate trades in all arms, and bank trades stayed available. The only treatment was how the focal player initiated a domestic offer. The three arms shared the same setup, chance seed, initial development deck and turn-keyed dice and theft streams. The runner checked each executed action against the live legal menu and checked that dice matched through the common prefix. The intervals resampled whole boards with all four seats together. Twelve excluded smoke games exercised the same path. [Runner](../../../tools/hybrid_pricing_study.py) · [Smoke](smoke.json)

The study used the planner at `f372e39c` with the runner and protocol frozen at `1e9ac91d`. After a temporary environment was removed, the run resumed from 198 completed assignments with the same Python version, source digest and pinned Catanatron revision. Nine completed games independently reproduced every move, trade, roll and winner across the two environments.

To verify the published results, run from the repository root with locked dependencies.

```sh
uv run --locked python -m tools.hybrid_pricing_study smoke --verify
uv run --locked python -m tools.hybrid_pricing_study panel --verify
```

To reproduce gameplay, use a separate checkout at `1e9ac91d`, set `PYTHONPATH=src:.`, and run the same commands without `--verify`. Each case records moves as exact legal-menu indices. Timing samples vary by host.
