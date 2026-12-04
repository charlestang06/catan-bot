# Can a possible domestic trade reveal an earlier rival settlement?

**The trade signal did not establish a predictive improvement.** On 64 additional four-player boards, the frozen player nominated 274 projects. Nine closed to a rival during the first four table turns and 31 did so within eight. Adding a public estimate of which exchanges could finance a settlement improved eight-turn rival-first Brier by 0.00041. The paired 95% whole-board interval ran from −0.00227 to +0.00095 for the difference. Negative differences favor the new forecast. [Fresh results by field and horizon](summary.json) · [Individual public predictions](fresh-predictions.jsonl.gz)

| Rival-first Brier, lower is better | Four table turns | Eight table turns |
| --- | ---: | ---: |
| Training-only distance frequencies | 0.02896 | 0.09723 |
| Original structural forecast | 0.02294 | 0.07015 |
| Estimated domestic opportunity at the fitted 25% weight | **0.02282** | **0.06973** |
| Full-strength trade estimate | 0.02399 | 0.07032 |

The four-turn paired difference was −0.00012 (95% interval −0.00109 to +0.00071). The 25% treatment changed 58 eight-turn predictions, raising risk at 50 and lowering it at eight. Thirteen of those 50 higher-risk projects actually closed to a rival. Eight-turn improvement was concentrated at peer tables, where Brier fell from 0.08240 to 0.08111. At mixed tables it rose from 0.05987 to 0.06019. Nine-class raw Brier went from 0.31120 to 0.30913 (difference −0.00207, 95% interval −0.00617 to +0.00113). [Paired intervals and field counts](summary.json)

The eight-turn event occurred in 11.31% of projects. Mean estimated risk rose from 5.88% to 6.20%. Nine of eleven projects priced between 30% and 50% actually went to a rival. Adding trade opportunities reduced zero-risk predictions from 116 to 112, with one actual denial still receiving zero. These risks use only the observation before the focal move. [Reliability bins and original assumptions](summary.json) · [Native game trajectories](fresh.jsonl.gz)

The original forecast’s advantage over a distance lookup replicated on this independent set. Combining both held-out panels yields 552 projects on 128 boards and 51 rival closures within eight turns. Its eight-turn rival-first Brier was 0.05515 against 0.07959 for the binary distance lookup (difference −0.02444, paired 95% interval −0.03530 to −0.01449). At four turns it scored 0.02289 versus 0.02903 (difference −0.00614, interval −0.01052 to −0.00239). These binary distance estimates directly fit each endpoint on the original 32 boards. The first study's nine-class distance control instead starts with a smoothed nine-class prior. [Original and independent panels shown separately](replication.json)

## What happened on the closing turns

The 31 rival-first labels came from 28 different settlement purchases in 22 games. Six purchases followed an accepted domestic offer, eight followed a maritime exchange, and nine followed a paid road on that turn. These categories overlap. A single purchase can close two enrolled targets. On the seven affected projects where the closing seat took part in a completed domestic trade, the forecast raised the estimated rival risk by an average of 2.78 percentage points. It raised risk by 0.48 points across the other actual closures. This retrospective breakdown was collected after predictions, using native action traces. [Purchase-by-purchase receipts](market-receipts.json) · [Counts and probability changes](market-summary.json)

The remaining zero-risk error was board 811388031. On turn 25 seat 3 nominated site 8, two unpaid roads away for itself and one away from a rival. On turn 31 seat 1 moved the robber, played Year of Plenty, built a road and settled exactly at 8. That turn included no domestic or maritime trade. A feasible paid road in the geometric forecast and a small set of sampled dice and hands missed the finishing resources from the development card and robber. [Full closing-turn receipt](market-summary.json)

## The transaction model

A prior replay audit found an accepted domestic offer on nine of twenty rival-closing turns. This experiment asks whether a forecast can identify the resulting opportunities before either player acts. It retained the 24 public hand/dice scenarios, competing locations, port rates and seating order from the earlier forecast. [Original funding evidence](../financing/summary.json) · [Public race forecast](../forecast/README.md)

On a later ordinary turn, a seat with a directly connected open site can pursue a domestic trade when its sampled hand lacks one settlement ingredient. Already affordable cities, settlements and bank/port exchanges supply outside options. The model uses v8's one- or two-card prices, tests which price leaves enough cards for the purchase, and estimates each recipient's willingness from their public hand support. It accounts for the recipient's ability to surrender a card, build preparation, and immediate scoring opportunity. It chooses one recipient from these marginal estimates. The candidate trades and acceptance probabilities are hypothetical. The player cannot see the real rival hands, which future offer will be made or whether it will be accepted. After the hypothetical exchange, the target still competes with all other payable sites and purchases. The model approximates acceptance and evaluates each turn separately. [Implementation](trade_model.py) · [Registered proposal and evaluation](PROTOCOL.md)

Training used the original study's 148 projects on 32 boards, with a fixed grid for the fraction of the hypothetical trade effect. A 25% mixture gave development rival-first Brier 0.03357, compared with 0.03361 for zero and 0.03470 for full strength. The file hashes and selected weight were registered before the fresh prediction study was scored. The prior 64-board adjudication panel served only to identify the question. [Frozen model and training results](freeze.json) · [New board identities](assignments.json)

## Reproduction

Use the pinned gameplay and previous forecast files from the parent report. The existing freeze contains the developed coefficient. The `replay` command for public predictions recalculates every new probability from its original snapshot. The native `replay` mode checks a peer and mixed game’s complete default action history.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
lane=docs/experiments/v8-destination-race/forecast-trades
python "$lane/fresh.py" check
python "$lane/evaluate.py" check
python "$lane/fresh.py" replay
python "$lane/evaluate.py" replay
python "$lane/receipts.py" check
python "$lane/replication.py" check
```
