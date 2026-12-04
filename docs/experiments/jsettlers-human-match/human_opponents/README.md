# Tournament-trained Practice opponent

Start a classic four-player Practice game with three `human-tournament-v2` opponents. The lobby title says **Human-trained opponents**, and each seated worker prints its policy and model when it first acts. Run this command from the repository root to play. [Practice guide](../../../../integrations/jsettlers/README.md)

```sh
./integrations/jsettlers/play.sh --human-trained
```

## What the opponents learned

The opening models rank each legal settlement and attached road using the human's board at that decision. They were fitted on 70 Division 1 tournament games. On 35 separate boards, the opponent chose the human's exact settlement 136 times out of 280 (49%), versus 101 (36%) for V8. For roads the counts were 183 (65%) and 147 (53%). [Opening evaluation](OPENING.md)

For ordinary spending, 3,490 paid purchases from the same 70 training boards supply a public estimate of which purchase humans made given that they spent. It considers the four players' visible points, pieces, held-card counts, played Knights and awards. Setup and free roads are excluded. On the other 35 Division 1 boards it predicted 859 of 1,764 purchases (49%). Always predicting the most frequent training purchase, a road, matched 622 (35%). The tournament feed does not show the player's hand or every legal alternative at those decisions. [Purchase results](spending-results.json) · [Tournament archive](../../tournament-replays-2026-12-02/RESULT.md)

The game also needs to choose when to save resources, trade with the bank or play a card. A second model learned from 440 decisions with verified hands and legal menus on five four-player STAC league boards. It combines the tournament purchase preferences with resources the acting player can see and the available actions. V8 supplies midgame placement targets, robber choices, development-card tactics and certified winning sequences. Player trades use the planner's existing offer pricing and replies with the exact-purchase restriction disabled in this preset. The Division 1 archive records completed deals and omits unanswered offers. [Practice policy](../../../../src/colonist_rl/planner/human_opponent.py) · [STAC decision corpus and attribution](../../../../datasets/stac-decisions-v1/README.md)

Version 2 gives a legal, affordable settlement priority during ordinary spending. With all five settlements on the board, it looks for a city upgrade that returns a settlement piece. It can use bank or port exchanges to fund the build. When it already has an open site, it keeps the wood and brick needed to settle there. It can spend surplus road materials to open another site, or use a road to claim or defend Longest Road. A verified winning sequence takes priority. [Orange replay cases](../../../../tests/test_orange_practice_builds.py)

The seven other STAC boards test how the playable policy's decisions compare with human choices on recorded menus. Whole games stay together in both datasets. The STAC comparison also informed integration of the spending model, so those results are descriptive. [Human-league evaluation](STAC.md)

On those boards version 1 matched 227 of 300 human purchase kinds, versus 215 for V8. Across all 585 discretionary post-roll decisions, version 1 matched 328 versus 336 for V8. Version 2 matched 344 of 585. It matched all 45 human settlement purchases and all 28 city purchases. Its agreement on the 150 human road purchases fell from 104 to 91. [Version 1 human decisions by category](stac-opponent.json) · [Version 2 comparison](settlement-priority.json)

## How competitive is this opponent?

We played 32 matched four-player boards, rotating one seat between version 1 and V8 against three ordinary V8s. Both versions of each game used the same initial development deck, turn-indexed dice and steal streams. The trained seat won 5 of 32 games, versus 8 of 32 for V8. Four boards flipped toward the trained opponent and seven toward V8. The paired difference was −9.4 percentage points, with a 95% seat-stratified board-bootstrap interval from −28.1 to +9.4. [Version 1 paired results](match-strength.json) · [Match runner](match_strength.py)

Version 2 won 6 games on those same 32 boards, up from 5 for version 1. On 32 additional boards reserved for the final comparison, it won 6, up from 4. The fresh-board paired difference was +6.25 percentage points, with a 95% seat-stratified board-bootstrap interval from −6.25 to +18.75. Across both sets, the focal bot built 132 settlements after setup, up from 112, and bought 219 roads, down from 281. These games establish the change in spending. Playing strength against humans remains unmeasured. [Per-board results](settlement-priority.json)

## Reproduction

The released weights are packaged with the Python policy. Regenerate the spending model and its tournament scores from the local datasets with the command below. Opening and STAC evaluation commands are in their linked reports. [Spending model fit](train_spending.py)

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/jsettlers-human-match/human_opponents/train_spending.py
```
