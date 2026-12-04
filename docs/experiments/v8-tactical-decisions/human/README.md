# What was actually stolen or collected?

On seven held-out league boards the agent's public hand tracker predicted the type of 101 cards stolen by humans with a Brier error of 0.589. Treating the bounded hands as equally likely gave 0.597. The paired difference was −0.0081, with a 95% game-resampled interval of −0.0223 to +0.0010. Each model substantially improved on giving all five resources equal probability. The results give little evidence for a preference between the two ways of weighting compatible hands. [Results](summary.json) · [Observed choices and public predictions](decisions.jsonl.gz)

| Held-out target | Choices | Games | Equal resource counts | Bounded hands | Belief tracker |
| --- | ---: | ---: | ---: | ---: | ---: |
| Type of card stolen, Brier error | 101 | 7 | 0.800 | 0.597 | 0.589 |
| Theft where victim hand composition was uncertain | 47 | 6 | 0.800 | 0.734 | 0.720 |
| Number of cards from the human's Monopoly declaration, absolute error in cards | 6 | 4 | 1.475 | 0.022 | 0.123 |

The human declarations included zero payouts. For only two of the six held-out declarations did any opponent's bounds allow different quantities of the declared resource. On those two, absolute error averaged 0.089 cards for bounded hands and 0.492 for the tracker. In the five development games, the tracker predicted all six chosen payouts exactly. Four of those choices also had no uncertainty about the declared resource within the individual bounds. These small, selectively chosen declarations cannot establish which resource the human should have called. [Data provenance and original league split](../../../../datasets/stac-decisions-v1/README.md)

Each forecast saw the acting player's observation immediately before the move. The successor from the same actor at the next game version supplied the label. The code verifies the hand delta and corresponding native steal or Monopoly transfer. All 185 recorded victim-bearing steals and 12 recorded declarations in the verified source prefix had such a successor. The stricter source flag requiring a prefix free of previously ambiguous private outcomes leaves five held-out steals and zero held-out Monopoly declarations. The normalized histories after those boundaries still hide other seats' private outcomes from the acting observation. Scores average within each game before averaging across games. The bounded version uses at most 96 feasible compositions per rival, with that player's public count, floor, ceiling, other seats' known minimums, and the supply available. [Protocol](PROTOCOL.md) · [Scorer](check_hands.py)

Run `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-tactical-decisions/human/check_hands.py check` from the repository root.
