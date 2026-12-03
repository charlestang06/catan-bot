# Buying a development card before an affordable settlement

Buying the card first won **53 of 128** full games from setup. Released v8 won **50 of 128** on the same boards, in the same seats, against the same opponents. The paired difference was **+2.34 percentage points**, with a 95% interval from **−3.13 to +7.81**. Eight stock losses became wins and five stock wins became losses. This screen leaves a stronger and a weaker policy both plausible. The released planner stays at v8. [Frozen protocol](PROTOCOL.md) · [Results and examples](summary.json)

| Opponent table | Boards | Stock wins | Card-first wins | Difference in percentage points | Paired 95% interval | Games changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 64 | 18 | 21 | +4.69 | −1.56 to +10.94 | 23 |
| One v8 peer and two specialists | 64 | 32 | 32 | 0.00 | −7.81 to +7.81 | 26 |
| Both | 128 | 50 | 53 | +2.34 | −3.13 to +7.81 | 49 |

The change applied once in 49 games. In 46 of those, the planner had already named the exact vertex. In six, its funding planner selected the settlement. The public choice rule required a legal settlement and a legal card and a hand unable to pay for both directly. The other 79 pairs produced identical actions, offers, draws and outcomes on the matched inputs. Both focal players used stock v8 trade pricing. The 128 boards were layout-disjoint from 1,659 previously assigned layouts. [Playable challenger](candidate.py) · [Frozen schedule and source hashes](freeze.json)

## What happened to the exact site?

The focal player built the originally selected vertex in **42 of 49** games. It built one on the same turn, 27 on its next own turn, and 14 later. In two games a rival built on the exact site. In one, the focal player built an adjacent settlement that ruled out the original site. In four, the site and its neighboring vertices remained unoccupied at game's end. Each player saw only their ordinary observations during play. The card actually drawn on the changed decision was a Knight 21 times, Victory Point 11, Road Building seven, Year of Plenty seven and Monopoly three. These card faces were available to the evaluator after the purchase. [Paired game journal](games.jsonl.gz)

- **A gained win.** On board 998231017, seat 0 had five points and could settle its chosen vertex 0 on turn 34. It bought a card and drew Road Building. It reached 10 on turn 54 with that vertex still available by the distance rule. In the settlement-first game, seat 3 won on turn 57 while seat 0 had eight.
- **A lost win despite recovering the site.** On board 998231005, seat 2 bought its card on turn 20, drew Year of Plenty and built the intended vertex 49 on its next turn. The settlement-first player won with 10 points. The card-first player finished with seven and seat 3 won.
- **A rival claimed the destination.** On board 998231029, stock seat 2 settled vertex 0 on turn 44 and won. After the challenger deferred it, a rival settled there on turn 49 and seat 1 won. The paired records identify the first change and the subsequent sequence. They cannot isolate the contribution of an individual card, dice total or site to the final result. [Complete game pairs](games.jsonl.gz)

The earlier eligible-position study favored the card in 27 of 80 continuations versus 23 for the settlement. In this independent, whole-game screen, the net gain came entirely against three v8 peers. The next test should estimate whether the acting player can afford to wait for its next own turn using live production and visible competitors' access to the exact site. Both quantities are available before a blind card purchase. These simulated opponent fields provide no human win-rate estimate. [Earlier fork experiment](../README.md)

## Reproduce

From the repository root, rescore the checked-in journal or replay the selected pairs. The replay includes the two first scheduled boards, the first win gained and lost, and the first exact site delivered. Change the last argument to `play` to regenerate all 256 games from the frozen inputs.

```sh
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
script=docs/experiments/v8-expansion-choice/card-forks/full-games/run.py
.venv/bin/python "$script" score
.venv/bin/python "$script" replay
.venv/bin/python -m pytest -q -p no:cacheprovider docs/experiments/v8-expansion-choice/card-forks/full-games/test_card_first.py
```

The scorer checks all 128 board assignments, winner and point records, deck fingerprints, common turn-indexed dice, and unchanged pairs. The arena verifies each menu choice during gameplay and checks the first differing action against the recorded override. The interval uses 20,000 whole-board paired bootstraps within opponent-field and focal-seat strata. [Runner and scorer](run.py)
