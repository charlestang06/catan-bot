# Settling now versus buying a card at the same position

**Settling first won 179 of 448 continuations. Buying a development card first won 147.** We found eligible positions on 56 of 128 fresh starts and played eight common futures at each. Even among the 37 positions where the selective rule chose to buy the card, it won 100 continuations to the immediate settlement's 120. [Every original observation and game ending](boards.jsonl.gz) · [Scored outcomes and intervals](summary.json)

| Positions at the original decision | Boards | Paired futures | Settlement wins | Card wins | Gains / losses from card | Card minus settlement, percentage points (95% whole-board interval) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All eligible | 56 | 448 | 179 | 147 | 44 / 76 | −7.14 (−11.16 to −3.13) |
| Rule buys a card | 37 | 296 | 120 | 100 | 27 / 47 | −6.76 (−11.15 to −2.36) |
| Rule keeps the settlement | 19 | 152 | 59 | 47 | 17 / 29 | −7.89 (−15.79 to 0.00) |
| Three v8 peers | 27 | 216 | 69 | 54 | 19 / 34 | −6.94 (−12.50 to −1.85) |
| One v8 peer and two specialists | 29 | 232 | 110 | 93 | 25 / 42 | −7.33 (−13.36 to −1.71) |

The estimated advantage of buying the card differed by 1.14 points between accepted and declined positions (95% interval −7.81 to +10.33). Among the 37 accepted positions the card won more often on three, less often on 16, and equally often on 18. Combining the selected action at every root implies −4.46 points against always settling (−7.59 to −1.56), and +2.68 against always buying the card (0.00 to +5.58). These are effects conditional on encountering this decision. The separate full-game panel estimates the effect from setup. [Matched games from setup](../arena/README.md)

## When did the player get the settlement anyway?

| Rule at the root | Funding forecast by next turn | Observed funded by next turn | Exact site by next turn | Funding forecast by two turns | Observed funded by two turns | Exact site by two turns | Eventual exact site |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Buys card, 296 card paths | 48.9% | 67.2% | 63.2% | 79.4% | 81.1% | 74.0% (219) | 87.8% (260) |
| Keeps settlement, 152 forced-card paths | 16.1% | 50.7% | 44.7% | 39.3% | 73.0% | 62.5% (95) | 80.3% (122) |

The rule identified positions where a deferred site was more likely to be built. Rivals took or closed the site in nine of 296 accepted card paths and 17 of 152 declined card paths by game end. The funding forecast especially underestimated recovery in the declined positions. Actual continuations allow the planner to trade, use development cards and change its spending. The forecast assumes production from the original board and owned maritime rates. Of the 382 card paths where the focal player eventually secured the exact vertex, 128 ended in a win. Returning to the intended site is only one part of the race to ten points. [Public economic and rival model](../policy/README.md) · [Fates by position](summary.json)

Three examples were selected by rules fixed before the run. Native vertex IDs are specific to each board.

- **Accepted, gained.** On mixed board 999243071, seat 3 could settle 22 on turn 33. The rule forecast safe recovery in 25/32 hypothetical paths. After buying a card the player secured 22 in all eight continuations, seven by the second following turn. Buying the card won seven games and settling immediately won five.
- **Accepted, lost.** On peer board 999243002, seat 1 had already named vertex 49 on turn 55. The same forecast gave safe recovery in 27/32. After the card the player bought 49 in four futures, closed it by building next door in two, and left it open in two. Buying the card won two continuations and settling immediately won three.
- **Declined, gained.** On mixed board 999243027, seat 1 could settle its intended vertex 5 on turn 35. The forecast found only seven of 32 paths payable by the second following turn. In the forced-card games the player could pay in six of eight by then, had settled 5 in five, and eventually settled it in all eight. Buying the card won seven to settling's six. [Per-board public forecasts and outcomes](summary.json)

## How the comparison works

The development panel started on 128 new boards. We recorded the first time the stock player chose a settlement when it could instead buy a development card and lacked the resources to pay for both purchases directly. The initial 64 boards per opponent field included all four focal seats equally. The decision journal contains the acting player's original observation, exact settlement vertex, prior target, affordability and rival forecast, and every continuation. [Registration and eligibility](PROTOCOL.md) · [Frozen board assignments and source hashes](freeze.json)

The two forced first actions share the board, hand, opponent hands, trade history and planner memory. Every future pairs the remaining deck, turn-indexed dice and indexed robber steals. Stock v8 plays every later focal action. The same three opponents continue in both arms, including their learned prices or specialist trade policies. The selective rule sees only the original player's observations. Its decision is fixed across the eight continuations of that position. Eight trials have limited precision for a single position. [Implementation](study.py)

For economic recovery, we checked the first subsequent normal post-roll focal menu at which the hand and owned-port rates could pay a settlement, allowing available bank stock. Exact site acquisition also depends on the player's competing purchases and on the other players. The first and second following own-turn windows include the rest of the current turn and the next four and eight table turns respectively. Each board contributes once to the uncertainty calculation, with all eight of its paired futures together.

## Reproduction

From the repository root, rescore the full journal or replay the first enrolled board and all eight matched futures in each opponent field. The full development panel uses the original source identities and a maximum of three workers.

The stored journal rescored to the published summary. The first enrolled board in each field reproduced the full public starting observation and all 32 branch endings byte for byte. An independent count from the raw journal reproduced the accepted and declined win totals.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
study=docs/experiments/v8-conditional-settlement/forks/study.py
.venv/bin/python "$study" score
.venv/bin/python "$study" replay
.venv/bin/python "$study" run --workers 3
```
