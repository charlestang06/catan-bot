# What the settlement produced during the wait

Across the three previously selected examples, the instant settlements paid 15 resource cards during 24 matched waits. Thirteen waits yielded at least one resource card. The player who bought a development card could still win while the other branch collected resources at the site. The table shows what happened before the exact purchase, either game ended, or two following own turns elapsed. [Per-roll receipts, card actions and game endings](results.json)

| Board and intended site | Instant settlement's receipts in eight futures | Futures with receipts | Initial card draws and use during the wait | Card branch reached site by two turns | Wins, settle / card |
| --- | --- | ---: | --- | ---: | ---: |
| 999243002, vertex 49 | 4 wheat | 4/8 | 7 Knights, 6 definitely played. 1 Victory Point. | 4/8 | 3 / 2 |
| 999243027, vertex 5 | 6 sheep, 1 wood | 5/8 | 5 Knights, all definitely played. 3 Victory Points. | 5/8 | 6 / 7 |
| 999243071, vertex 22 | 3 wood, 1 sheep | 4/8 | 2 Year of Plenty, 1 Knight, 1 Road Building and 1 Monopoly, all held through the cutoff. 3 Victory Points. | 7/8 | 5 / 7 |

On peer board **999243002**, seat 1 could settle vertex 49 on table turn 55. Under chance key **5634772407082465375**, buying a card dealt a Knight that seat 1 played on turn 59. The vertex was still unbuilt at the end of its second following turn, turn 63. In the other branch, settling 49 immediately yielded one wheat on the turn-61 roll of six. Seat 1 won the settlement-first game, and seat 2 won the card-first game. The matched games differed in subsequent choices as well as that wheat. [Archived position and counterfactuals](../boards.jsonl.gz)

## Measurement

This retrospective audit uses the three examples selected by the existing decision-fork protocol and its original eight seeds per board. It reruns the original legal first purchases and stock continuations, comparing the entire resulting records byte for byte, including winners and four-seat scores. The observer reads each card identity after the policy has chosen to buy. It verifies that the deck lost exactly that card. Victory Points score while held. For playable types, exhausting the supply of other copies proves that the original card was used. Matching plays with indistinguishable alternatives can be reported as ambiguous. None of these 24 histories required that label. A card held at cutoff may be useful later. [Parent experiment](../README.md) · [Audit source](study.py)

For each roll in the immediate-settlement branch, the audit sums production for every building on every unblocked tile with that number. A settlement contributes one and a city two. The pinned engine pays a resource only when the bank can cover its full table-wide demand. The audit compares the resulting five-resource changes for every player with the actual native hand changes on every audited roll. These checks identify the resources actually paid from the exact vertex. No bank shortage canceled a receipt from these three sites during the counted waits.

The compared branches share the dice by table turn. We include only rolls both branches actually reached, through the card branch's post-roll purchase of the exact site or the earlier terminal or two-turn deadline. When another player's building blocks the target, the cutoff still applies. For card plays we also exclude any same-turn action after the exact purchase and conservatively omit card actions on the settlement branch's terminal turn, because the branches may take different actions within a turn. The receipts quantify one part of the immediate purchase's return. The totals do not assign the final win to an individual resource or card.

From the repository root, reproduce all 48 original continuations on one worker and verify the published receipt file.

```sh
PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/experiments/v8-conditional-settlement/forks/cost-of-waiting/study.py
```
