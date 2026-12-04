# What changed in the rival’s purchase after each road?

The production forecaster recognized a change in the rival’s incentive on the road to settlement 20. After the rival’s public roll, its most likely purchase matched the subsequent action on both branches. On the road to settlement 31, the model put modest weight on the impending block. The rival’s revealed Year of Plenty choices made the two branches distinguishable. All four native games reproduced their archived full-game action hashes. These are two selected historical positions. [Four branches, forecasts and outcomes](results.json) · [Focal public observations](public-views.jsonl.gz)

## A rival abandons settlement 20

On board 811390015, seat 3 could buy edge 15 toward site 14 or edge 24 toward site 20. Seat 2 already had a road connected to 20 and would act three turns later. At the focal decision, public information fixed its hand at one brick, one sheep and two ore. Its actual turn-20 hand after three rolls was two brick, five sheep and two ore on either branch. With edge 15 on the board it exchanged four sheep for wood and passed, then settled 20 on turn 24. With edge 24 it exchanged four sheep for wheat, bought a development card and left site 20 available. The focal seat eventually settled there on 29. The same rival won the two games. [Original native transactions](../../v8-destination-race/road-pairs/site20.json)

| Forecast for seat 2’s turn 20 | Edge 15, development | Edge 24, development | Edge 15, pass | Edge 24, pass |
| --- | ---: | ---: | ---: | ---: |
| Immediately after the focal road on 17 | 8.2% | 17.9% | 77.6% | 63.9% |
| After the rival’s roll, before its exchange | 21.8% | 58.5% | 70.0% | 19.5% |
| After its public exchange | 0.0% | 80.6% | 86.0% | 19.3% |

The new road raised the predicted chance of a card purchase while lowering the chance of saving for a settlement at an exposed site. At the road decision, passing was still the single likeliest reply in both branches. The model gave the rival **5.1%** to occupy or block 20 on turn 20 after edge 15 and **5.5%** after edge 24. The stock rival’s actual settlement came on its *following* turn. The one-turn occupancy probabilities did not predict who would eventually own 20. The isolated new destination controller retained stock edge 15 with the original planner’s live memory. [Public forecasts and original decisions](results.json)

## A robber steal and a development card close 31

On board 811361011, seat 1’s edge 7 secured Longest Road elsewhere. Edge 39 secured the same award while connecting 31 next to its existing target 30. The rival at seat 3 had two publicly possible hands and one hidden development card. At turn 43 the model assigned **9.1%** to a seat-3 claim or block of 31 during its next purchase line after edge 7, and **9.4%** after edge 39. On turn 45 seat 3 moved the robber and stole wood on both branches. The forecaster then gave more than 61% to buying a road and zero to a funded settlement in both branches. The unplayed card was outside its forecast. [Historical hands, opponent choices and chance controls](../../v8-destination-race/position/README.md)

After seat 3 revealed its Year of Plenty choices, the forecaster assigned zero to a settlement after the two sheep it chose against 7 and **87.9%** to a road followed by settlement 32 after the wood and sheep it chose against 39. When the rival subsequently paid for road 41, its probability for settlement 32 became **89.8%** against 39. The rival built there immediately, closing 31. After edge 7 the focal player eventually closed 31 itself by building at 30 on turn 51. The isolated new destination controller retained edge 7 on the original stock prefix. [Forecasts before and after each public move](results.json)

## Verification

The runner creates an isolated local checkout of historical gameplay at `63b5c19e`, restores the recorded destination-race experiments from `89209e3d`, and overlays the two production modules fingerprinted in the results. Both alternative directions are the actions and continuations from the archive. The separate controller test is a one-time call at the original decision using the stock player’s live state. It cannot change either historical continuation. Predictions at all checkpoints use only the focal player’s observation. Later public actions provide labeled outcomes and refreshed forecasts. [Replay implementation](study.py)

```sh
.venv/bin/python docs/experiments/v8-rival-purchase/road-replays/study.py check
```
