# The two human card purchases

On 47 source-labeled STAC league decisions, a player had both a legal settlement and a development card available. The hand could directly pay for either, and was short of paying for both at once. The player bought a card in just two cases. The selective rule identified both, and also recommended a card at 23 other decisions. In 19 of those 23 the player bought a settlement, in three a road, and in one they played a Knight. [Public decisions, legal sites, predictions and observed actions](results.json)

| Previously assigned STAC boards | Qualifying menus | Human card purchases | Menus where the selective rule could override v8 | Selective card recommendations | Exact action matches, stock / conditional / always-card challenger |
| --- | ---: | ---: | ---: | ---: | ---: |
| Five development boards | 16 | 1 | 12 | 7 | 12 / 7 / 3 |
| Seven holdout boards | 31 | 1 | 27 | 18 | 18 / 8 / 1 |
| Both | 47 | 2 | 39 | 25 | 30 / 15 / 4 |

In `s2-league5-game4`, the player held one of each resource. It was table turn 39, and vertex 29 was the only legal settlement. After buying a card, they bought road 23 the same turn and settled 29 on turn 55, four personal turns later. The bot's purchase forecast estimated it could fund the settlement within two turns on 24/32 paths. In the other case, `s1-league3-game3`, the player passed up vertex 18 on turn 86 and bought a card. The recorded observations end on turn 89, before the player's next turn or a subsequent purchase at 18. [Event-level audit](score.py) · [STAC sources, splits and reconstruction limits](../../../../datasets/stac-decisions-v1/README.md)

Each observed menu is scored with fresh policy memory, so a human player's earlier choices cannot consume the bot's once-per-game intervention. The seven holdout boards were previously examined by this project. The observed choices can test whether the new rule behaves like these players. They do not give outcomes for unchosen actions.

From the repository root run `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-conditional-settlement/human/score.py verify`.
