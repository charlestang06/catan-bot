# Which settlement site gives v8 a better continuation?

The challenger won **43/128 games (33.6%)**, compared with **40/128 (31.3%)** for the released v8. Its three extra wins came against the mixed field. Against three learned-price v8 peers, both players won 16/64 and their decisions diverged on one board. The pooled gain of **2.34 percentage points** fell short of the three-point threshold set before play. The released v8 remains the control and the 256 reserved confirmation boards are unplayed. [Frozen protocol](PROTOCOL.md) · [Counts and intervals](screen-summary.json)

| Opponents | Boards | V8 wins | Challenger wins | Gained / lost | Difference in percentage points (paired 95% interval) | Boards with a changed decision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Three learned-price v8 planners | 64 | 16 | 16 | 0 / 0 | 0.00 (0.00 to 0.00) | 1 |
| One learned-price v8 planner, ore–wheat–sheep and port specialists | 64 | 24 | 27 | 3 / 0 | +4.69 (0.00 to +9.41) | 7 |
| Combined | 128 | 40 | 43 | 3 / 0 | +2.34 (0.00 to +4.71) | 8 |

The paired intervals resample physical boards within field and focal seat. Only three focal win outcomes changed. An exact two-sided sign test on those discordant outcomes gives p = 0.25. The peer interval collapses to zero because each observed pair had the same win outcome. Under independent exchangeable boards, the exact one-sided 95% upper bound on the frequency of a changed peer win outcome is 4.57%. Mean capped focal VP across all boards was 7.563 for v8 and 7.617 for the challenger. [Complete game records](screen-games.jsonl.gz)

## What changed

The challenger entered the uncommitted settlement-selection routine 244 times. On 206 menus only one immediate settlement or city purchase was legal. Nine were near a finish and four had a protected stock site. Across 25 eligible menus, the next-building forecast kept v8's choice 17 times. Its eight changes were all substitutions of one settlement site for another. Six switched away from the existing destination and two returned to it after stock v8 would have switched. This panel has no game where the rule selected a city instead of a settlement. [Candidate and guards](candidate.py) · [Game and decision journal](screen-games.jsonl.gz)

On mixed board **996821019**, seat 1 had enough cards on turn 79 to pay for road 30 and a settlement. The agents made the same road. The original planner then settled its intended vertex 25. The challenger settled 26 and bought settlement 24 on its next turn. It won 10–9 on turn 87. Stock v8 bought three more roads, reached nine points and lost on turn 92. On board **996821011**, choosing site 6 first also turned a loss into a win, even though the following building purchase took **two own turns** versus **one** in the stock game. Both agents eventually owned sites 6 and 35. [All eight first forks](screen-next-purchase.json)

Across the eight first forks, the model predicted an average wait to the next building point of 2.52 own turns for the stock choice and 2.20 for its alternative. Six pairs actually recorded a subsequent city or settlement on both paths. Their mean waits were **2.0 turns in both arms**. The challenger built sooner once, equally soon three times and later twice. One more challenger made a subsequent building before the stock game ended, and on another board both games ended before a subsequent purchase. Development-card points and road awards are separate from this diagnostic. These observations give little evidence that the predicted speedup explains the three extra wins. [Observed purchases and predictions](screen-next-purchase.json)

## Verification and reproduction

The 128 boards used one balanced focal seat each, two complete games per board, and shared board geometry, shuffled development deck, turn-indexed rolls and indexed robber steals. The 128 screen layouts and 256 reserved confirmation layouts are all distinct and have no overlap with the 1,227 layouts checked from prior pricing studies. Each move was an original legal action, each dispatched offer passed validation, and every game ended with native and observed scores in agreement. For each intervention, the first difference in the complete action and offer sequences matched the challenger's recorded alternatives. The other 120 complete traces matched. An independent rescore regenerated the scorecard, and both arms on the first board of each field reproduced their entire journal entries. [Source and schedule lock](freeze.json) · [Runner](arena.py)

With the checked-in environment installed, run these commands from the repository root. The original source lock and game records are included.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/v8-expansion-choice/arena.py score
.venv/bin/python docs/experiments/v8-expansion-choice/arena.py replay
.venv/bin/python docs/experiments/v8-expansion-choice/next_purchase.py
.venv/bin/python docs/experiments/v8-expansion-choice/arena.py play --workers 5
```
