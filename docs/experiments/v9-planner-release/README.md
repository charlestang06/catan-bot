# V9 planner options

| Player | Trading | Decisions |
| --- | --- | --- |
| `v9` (default), `v9-discard-value` | Dynamic invitations and follow-up offers | Robber forecast and neural valuation of retained hands, spending and incoming trades |
| `v9-discard-search` | Same as `v9` | Also projects purchases for up to eight retained hands |
| `v9-discard-heuristic` | Same as `v9` | Preceding default with sequential heuristic discards |
| `v9-dynamic-control` | Dynamic invitations and follow-up offers | Previous default planner with the current public development-card supply rules |
| `v9-directed` | One offer to one player per own turn | The control used in the V8 and challenger comparisons |
| `v9-robber` | Same as `v9-directed` | Compares legal tile and victim pairs in 36 sampled futures, accounting for theft, blocked production and the purchases each player can fund |
| `v9-neural-value` | Same offer budget as `v9-directed` | Uses a trained 24-unit neural correction to value spending and incoming offers |
| `v9-robber-neural-value` | Same as `v9-directed` | Uses the robber forecast for tile and victim choices and the neural economic model for spending and incoming trades |

The simulator and evaluator accept these names as `--candidate`, `--baseline`, and entries in `--opponent-lineup`. For a same-seat comparison, use the same seed, number of games and opponents in both runs. All V9 tables use the same seeded deck and turn-indexed dice and steals. With `--games 4`, the focal player takes each seat once on the same board. JSettlers Practice accepts the corresponding flags and displays the selected opponent in the window.

```sh
uv run colonist-rl simulate --candidate v9-neural-value --baseline v9-directed --games 1
uv run colonist-rl evaluate --candidate v9-directed --baseline v9-directed --games 4 --seed 917420000
uv run colonist-rl evaluate --candidate v9-robber --baseline v9-directed --games 4 --seed 917420000
./integrations/jsettlers/play.sh
```

## Default V9

Current V9 selects the entire hand to keep when a seven forces a discard. The release evidence below used sequential heuristic discards. [Whole-hand discard comparison](../v9-discards/README.md)

The combined planner uses the public count of remaining development cards. It values a card already held after the deck runs out and stops crediting resources for a future development purchase, including after it buys the last card. The same rule applies when the robber forecast evaluates prospective hands. [Development supply and public information](../../development-supply-audit.md)

With that rule in place, the promoted default won **4 of 8 matched assignments** and the previous dynamic policy won **5 of 8**. The shared research runner played all four seats on each of two fresh boards against the same mixed lineup. The combined default completed 59 trades as proposer, sent 104 offers to multiple opponents and made 122 follow-up offers. Mean decision times were 24.3 ms for the combined default and 23.9 ms for the control. Two independent boards give insufficient precision to establish a win-rate improvement. [Frozen study and per-game records](results/supply-aware-default/) · [Wins, trades and timing](results/supply-aware-default/summary.json)

In a desktop game started without flags, four combined bots finished on turn 59 at 10–5–9–5. They completed 29 trades, including 14 from multi-player offers, and had five turns with more than one completed trade. All four workers used the combined model throughout. Seven simulator games also finished from the installed wheel. [Native default game](results/supply-aware-default-native.json) · [Package contents and CLI games](results/supply-aware-wheel.json)

To reproduce this supply-aware release, run the following from its archived source. The `v9` alias in this frozen manifest used heuristic discards. The committed cache reproduces the saved report on the recorded runtime. Use an empty cache directory to play the games again. [Research runner](../../v9-research.md)

```sh
git worktree add --detach ../v9-supply-aware-archive ffeff699
cd ../v9-supply-aware-archive
study=docs/experiments/v9-planner-release/results/supply-aware-default
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run python -m colonist_rl.v9_research --manifest "$study/study.json" \
  --output runs/v9-supply-aware-replay --cache "$study/cache" --workers 4
```

### Games before the public supply change

On two fresh boards, the combined default won 3 of 8 matched seat assignments and the previous default won 4 of 8. Each player took all four seats, against three previous-default opponents on one board and a mixed field on the other. The first different decision was a robber move in four assignments, a trade reply in three, and an exchange of two sheep for ore in one. Across its eight games, the combined default sent 100 offers to multiple players, made 150 follow-up offers, and completed 66 trades as proposer. Two boards give limited evidence about relative win rates. [Paired game records and opponent lineups](results/dynamic-default-comparison.json)

Starting desktop Practice with no flags seated four combined V9 players. They completed 29 trades in the native game. Of 137 offers, 85 went to multiple opponents and 22 of those offers became trades. All four workers finished without a fallback. Select `--v9-dynamic-control` to play the previous default. [Native game receipt](results/combined-default-native.json)

The release archives below were recorded before the public development-card supply change. To reproduce their exact trajectories, create a checkout of the recorded source. Run the historical replay commands in that checkout.

```sh
git worktree add --detach ../v9-planner-archive 51815035dbee10c32f8dd1d5002a77da686dbb94
cd ../v9-planner-archive
PYTHONHASHSEED=917406 uv run python docs/experiments/v9-planner-release/compare_default.py --check
```

## Why these settings ship

Directed V9 won 294 of 576 four-player assignments versus V8's 227 (+11.6 percentage points, paired 95% interval +7.1 to +16.1). It completed 8.14 trades per game versus 3.84 and bought 5.38 development cards versus 3.53. On a separate 56-board panel, it claimed Largest Army in 27 games versus five for V8. The previous dynamic V9, now named `v9-dynamic-control`, won 186 games to directed V9's 160 in a separate 512-board trading study. Each result measures play against the opponents in that study. Rated human win rates remain unmeasured. [V8 comparison](results/directed-v9-vs-v8.json) · [Award outcomes](results/awards.json) · [Dynamic trading comparison](../dynamic-market-arena/README.md)

| Challenger | Boards | Challenger wins | Directed V9 wins | Difference in percentage points, paired 95% interval |
| --- | ---: | ---: | ---: | --- |
| Robber planner | 336 | 181 | 173 | +2.4 (−2.4 to +7.1) |
| Neural economic model | 336 | 166 | 171 | −1.5 (−5.7 to +3.0) |

Each finalist faced seven equally weighted opponent fields with twelve assignments per focal seat per field. Each pair shared its board, deck, seat, opponents and dice on overlapping turns. The finalists used separate confirmation boards. Neither cleared the registered improvement criteria. On four 2025 Worlds layouts played by bots, released V9 won eight of sixteen seat assignments, the robber variant seven and the neural economic variant four. [Robber results](results/confirm-robber.json) · [Robber game records](results/confirm-robber-games.jsonl.gz) · [Economic results](results/confirm-value.json) · [Economic game records](results/confirm-value-games.jsonl.gz)

All V9 modes use the released neural opening-settlement model. A learned opening-road selector tied directed V9 at 49 wins on 112 boards, a learned discard policy won 48 to 49, and a second-settlement selector tied at 31 wins on 48 separate boards. Predicting when a Knight would move the robber again improved the forecast of blocked production, but the simpler robber planner and that variant both won the same 16 of 24 games. These results informed which modes to expose. [Other model comparisons](results/other-models.json)

## Combining the robber and neural economic policies

Using directed trading, the combined player won **31 of 56** matched seat assignments. Robber alone also won 31, directed V9 won 29 and neural value alone won 25. Each of the four players faced the same opponents on 14 fresh boards, two per field, from all four seats. The 224 games used matched decks, dice and steal randomness within each assignment. [Game records](results/combined-games.jsonl.gz) · [Per-field wins and paired comparisons](results/combined.json)

| Comparison player | Wins out of 56 | Combined minus comparison, percentage points | Paired 95% interval |
| --- | ---: | ---: | ---: |
| Directed V9 | 29 | +3.57 | −7.55 to +14.69 |
| Robber alone | 31 | 0.00 | −9.81 to +9.81 |
| Neural value alone | 25 | +10.71 | +1.39 to +20.04 |

The intervals use each physical board as one independent observation and are unadjusted across the three comparisons. Adding neural spending to robber alone gained five assignments and lost five others. Of the 47 games where the two players made different decisions, the first difference was an ordinary move in 34 and an incoming trade reply in 13. Against neural value alone, all 50 games with different decisions first diverged on a robber move. The combined option keeps the original robber forecast and applies neural valuation to spending and trade replies. [Decision counts and comparisons](results/combined.json)

To verify the saved results and replay one assignment with all four players, run the command in the archive checkout above. To rerun all 224 games, omit `--replay-sample`.

```sh
PYTHONHASHSEED=0 uv run python docs/experiments/v9-planner-release/compare_combined.py --replay-sample
```

## Planner performance

V9 reuses a same-turn winning-line search while it evaluates the exact same observation. The result expires when the observation changes. Projected ports and legal road connections also take less work. Both directed and dynamic V9 use these routines. On 28 boards across seven opponent fields, the optimized directed player used **13.2% less decision CPU** (paired 95% interval 8.1% to 17.6%). Full-game CPU fell 11.3%. All 8,874 native moves and 1,024 offers matched the previous implementation, as did the winners and scores. Outgoing proposals alone took 12.9% more CPU. [Timing results](results/timing.json) · [Game and timing records](results/timing-games.jsonl.gz)

## Release checks

The three-for-one offer from the playtest is now a regression test. Red’s private hand was unknown. The test covers three recipient views consistent with having wood and later asking for brick. V8 declines all three and directed V9 accepts all three. Across all eleven wood-funded views consistent with the information available at the time, V9 accepts four. A separate test checks that V9 declines a trade that would give the proposer a certain winning city. [Trade regressions](../../../tests/test_v9_trade_market.py) · [Playtest reconstruction](results/playtest-reconstruction.json)

White builds the 8–3–4 settlement when its reconstructed hand can pay for it and builds the recorded road when missing wheat. Orange still chooses the port-side road in the reconstructed position. On the 56-board award panel, directed V9 took Longest Road at some point in 28 games versus 25 for V8. That difference was too small to establish an improvement. [Playtest reconstruction](results/playtest-reconstruction.json) · [Award outcomes](results/awards.json)

The original dynamic control and all four directed desktop modes finished native four-player games with their selected workers. In the game with four directed combined bots, the referee recorded 29 deals and 40 refusals. All 69 replies reached the correct proposer, as did all 168 directed replies in the original tests. Before accepting an incoming offer, the player verifies that its hand can pay and that the acceptance belongs to the current offer. From the installed wheel, all four directed policies and both dynamic policies finished simulator games. Leaving the candidate unspecified reproduced the explicit `v9` run. [Directed combined native game](results/combined-native.json) · [Original native games](results/native-smoke.json) · [Wheel contents and CLI games](results/wheel-smoke.json)

The integrated robber and neural players reproduced the full action histories of 14 confirmation games, one per opponent field for each player. Replaying the directed controls on the same assignments brought the total to 28 games, 8,077 actions and 957 offers. The checker uses the original experiments’ opponent settings, including their opening policies. The integrated directed player also made the same choices as the archived reference planner on 2,225 decision prompts from 42 human games, before and after applying the trade safeguard. [Per-field game traces and human replay digest](results/integration-parity.json) · [Confirmation opponents](confirmation_opponents.py)

Run the seven-field comparison in the archive checkout above. Omit `--with-controls` to run just the 14 challenger games.

```sh
PYTHONHASHSEED=0 uv run python docs/experiments/v9-planner-release/check_challengers.py --with-controls
```

The historical dynamic control reproduced the earlier default’s eight games across all four focal seats against dynamic and mixed opponents. All 2,923 actions, 632 posted dynamic quotes, 168 settled dynamic trades, terminal scores and winners matched. The regression checks hashes of the ordered actions and market events, including recipients, replies and settlements. Run it in the archive checkout above. [Eight reference games](parent-traces.json)

```sh
PYTHONHASHSEED=917406 uv run python docs/experiments/v9-planner-release/check_default.py --check
```
