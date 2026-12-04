# Play a full game with dynamic trading

Run the following command from the repository root to play four V9 bots with the combined robber and neural economic planner and dynamic trading. The game plays automatically and prints the winning seat, all four scores, and the trading totals for each seat.

```sh
.venv/bin/python tools/play_dynamic_trade.py
```

The default settlement rule lets the proposer choose between willing respondents. To give all four players dynamic trading and settle with the first willing respondent, run the following command.

```sh
.venv/bin/python tools/play_dynamic_trade.py --pricing direct --opponents dynamic --settlement first-accept --seat 2 --seed 497720001
```

The `--pricing direct` flag selects classic V9 with direct pricing for every dynamic seat. In the archived run with that planner, seat 4 won with 10 points. The final scores in seat order were 8, 7, 7, and 10. Seat 2 made 51 offers, including 29 addressed to multiple opponents. It completed 12 deals and had two turns with multiple deals. Seat 4 also had one turn with multiple deals. Use `--pricing negotiated` to play the same board with classic V9 testing a one-card opening price before paying two. Omitting `--pricing` selects the current default planner with its robber forecast and neural economic model.

Use `--games 3` to play three consecutive board seeds. Use `--opponents v9` to face the three single-offer V9 players from the comparison. `--opponents mixed` seats released V9, a strict planner, and a permissive planner clockwise from the dynamic trader. `--opponents tournament` seats three tournament-trained opponents. Seats are numbered 1 through 4. Repeating the same options reproduces the same board, chance stream, seating, and settlement rule. The play command loads the policy and trained weights from the installed package. [Play command](../../../tools/play_dynamic_trade.py) · [Production market](../../../src/colonist_rl/dynamic_play.py)

Offers and deals are counted for the seat that proposed them. A multi-deal turn means that a single player closed at least two deals while it held the turn. If a game reaches the runner's 4,000-step limit, the command reports the scores and exits with a nonzero status. [Off-turn counteroffer examples](COUNTEROFFERS.md)
