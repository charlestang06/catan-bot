# What the new rule would have done on previously studied purchases

These 150 positions already had full matched continuations for the two purchases. We applied the frozen Army rule to the original player-visible observations and selected the corresponding recorded branch. In every branch, stock v8 plays after the forced purchase. The earlier seven card recommendations helped motivate this experiment. The four rows have different sampling designs. [Per-position decisions and paired outcomes](positions.jsonl.gz)

| Previously sampled positions | Positions | Futures per position | New buys / released buys | Stock wins | Released pricer wins | Army rule wins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Two earlier decision studies | 99 | 8 | 4 / 5 | 307 | 305 | 304 |
| Older expansion pilot | 20 | 4 | 1 / 0 | 23 | 23 | 23 |
| All buys in the later pricer screen | 7 | 16 | 2 / 7 | 43 | 47 | 42 |
| Random sample of settlements in that screen | 24 | 8 | 0 / 0 | 54 | 54 | 54 |

On the seven old buy positions, the new rule withdrew five card recommendations. Following its choices gave five fewer wins in 112 futures than following the released pricer. On the 99 earlier positions it changed three recommendations and lost one win relative to the released pricer. The point estimates are sensitive to the actual remaining hands and few sampled futures. The intervals in the file resample positions with their futures together. [Cohort results](summary.json)

On board 997786082, vertex 32, another player had already played two Knights and held an unknown card. Conditional on drawing a Knight, the new forecast estimated 47% Army ownership after four own turns for card-first, against 31% for settling and buying later. The chance of actually drawing a Knight was only 44%. The revised blind-purchase advantage fell from +0.075 to +0.027 points, below the purchase threshold of 0.03125. In the recorded futures buying won 1/16 and settling won 0/16. On board 997786259 at vertex 9, the rule likewise chose to settle. That move won 10/16 against 9/16 for buying. On the first board it discarded a useful purchase. On the second it avoided a harmful one. [Earlier games and move sequences](../../waiting-cost-pricer/extended/positions/README.md)

The replay scorer checks the original deal hashes, common dice before either game ends, native winners, player-visible site and candidate hash. The prospective full-game and position experiments use different physical layouts. [Rescoring script](study.py) · [Additional disagreement protocol](FORKS.md)

## New futures on all six earlier disagreements

Across all 177 eligible observations of the preceding 384-board panel, the Army rule bought three cards and the released pricer bought seven. The rules disagreed on six boards, five withdrawals and one additional card purchase. We then played both actions on 16 previously unused chance tapes per board. The Army rule's choices won **37/96** and the released pricer's won **35/96**. The paired gain of **2.08 percentage points** has a 95% interval of **−13.54 to +14.58** when resampling the six positions, or **−6.25 to +10.42** when resampling future tapes within those fixed positions. [Selected decisions and frozen forecasts](disagreements.json) · [Paired results](disagreement-summary.json)

| By the fourth subsequent own turn | Army rule | Released pricer |
| --- | ---: | ---: |
| Claimed Army | 23/96 | 47/96 |
| Held Army at the horizon | 22/96 | 38/96 |
| Built a city | 60/96 | 37/96 |
| Settled the original site | 96/96 | 81/96 |
| A rival had already won | 38/96 | 35/96 |

At vertex 23 on board 997786124 the focal player had three points and two played Knights, and a rival showed eight points. The Army rule bought a card. It took Army within four own turns in **11/16** futures, against **1/16** for settling. **Neither action won a single game.** At vertex 42 on board 997786112, the focal player already had six points against a rival showing eight. Here the Army rule settled. Settling built a city within the horizon in 12/16 futures against 6/16 for buying, yet won **4/16** to the card's **9/16**. In both cases the secondary outcome moved substantially. Its value depended on how close the focal player was to actually finishing. [Full move and award records](disagreement-pairs.jsonl.gz)

```sh
PYTHONPATH=src:. .venv/bin/python docs/experiments/largest-army-race/archive/study.py verify
PYTHONPATH=src:. .venv/bin/python docs/experiments/largest-army-race/archive/supplement.py verify
```
