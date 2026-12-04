# Which settlement should the first road preserve?

**Keep released v8.** The two-site player and stock each won 17/64 fresh games. Two road directions changed, one per field. In one, the player secured both named sites while stock secured only one. The other changed no settlement outcome. Neither intervention changed the winner, so the independent reserve stayed closed. [Fresh results by field](screen-summary.json) · [Complete selection and settlement evidence](screen-decisions.json)

In the preceding race study, four redirected roads surrendered a settlement that v8 would have acquired. This experimental player prices the original and alternate settlements from both possible road branches. The first road can make both sites achievable in sequence, make one too late, or expose an abandoned site to a rival. [Earlier two-destination outcomes](../roads/destinations.json) · [New preregistered policy](PROTOCOL.md)

Each branch begins with the same live v8 state and a legal paid edge. The player predicts which seat first occupies each site or one of its neighbors. It forecasts funding the intended settlement, then asks whether it could still reach the other with its remaining hand, roads and settlements, the new production and any acquired port. Vertices next to each other cannot both be settled. The rule prices the value conceded if an opponent arrives first and compares the two purchase orders. It evaluates existing destination moves and equivalent Longest Road options with two named sites. [Decision implementation](player_pair.py) · [Source and assignments](freeze.json)

The public first-arrival window is eight table turns. The financing horizon extends through six subsequent own turns, with declining credit for delay. Rival risk beyond the short public window, future robber moves, discards, domestic trades and opponent development-card plays are unmodeled in the financing path. Actual matches retain all normal gameplay through a winner. [Detailed assumptions](PROTOCOL.md)

## Fresh decisions

The player priced both directions on 153 menus across 62 of 64 boards. Of those, at least one estimated rival-closure probability reached 8% on 45 menus across 36 boards. It compared 327 compatible and three mutually exclusive pairs. Thirty additional eligible paid-road menus lacked two distinctly priced destinations. Stock and challenger each won 6/32 peer and 11/32 mixed games. In this 64-board panel with zero focal-winner flips, the one-sided 95% upper bound on the probability of a flip is 4.57%. [Whole-game counts and intervals](screen-summary.json) · [Menu and compatibility audit](screen-decisions.json)

On peer board 811390010, seat 1 bought road 48 toward site 37 on turn 55 instead of ordinary road 13 toward site 12. The funding model rated the probability of paying for both sites within six own turns at 97% for stock and 91% for the new order. In the actual games, the rival closed site 12 by settling adjacent vertex 3 on turn 58 under either direction. Site 37 stayed empty and both players lost with six points. An affordable pair can disappear much sooner than the focal player expects. [Predicted financing, rival risk and observed occupants](screen-decisions.json)

On mixed board 811390015, seat 3 bought road 24 toward site 20 on turn 17 instead of road 15 toward 14. Under stock, the rival took 20 on turn 24 and the focal player acquired 14 on 33 and 34 on 49. Under the new policy, the focal player acquired 20 on turn 29 and still took 14 on 41. Both focal players finished with five. The same rival won on 52 against the new policy and on 68 against stock. The particular pair of settlements changed while the total focal settlements and victory points at the finish matched. [Executed roads, endpoint times and final scores](screen-games.jsonl.gz)

The original occupant of 20 still needed zero roads to reach it under either branch. The first rival divergence came on turn 20. In the stock game seat 2 exchanged four sheep for wood and settled 20 on 24. With the altered road it exchanged those four sheep for wheat, bought a development card on 20 and ended turn 24 without settling. The road redirected the rival’s purchase program even though the vertex remained physically accessible. [Rival hands, legal purchases, trade recipients and two native histories](site20.json)

## The six earlier decisions

The new rule kept stock at all six original sites where the one-site rule changed a road. It preserved a stock win on 811372012 and also declined the one-site rule’s winning alternative on 811372032. The funded two-site calculation actually scored diverting slightly higher on both positions, by 0.075 and 0.024 weighted points, respectively. Neither met the 0.12 decision margin. The rule priced fourteen pairs across these six decisions and every pair was geometrically compatible. On four of the six old changes, diverting still scored higher before the margin was applied. Preserving a winning branch there did not demonstrate that the rule correctly ranked both purchase orders. [Position-level native results](archive-summary.json) · [Detailed values on both directions](archive-games.jsonl.gz)

Board 811361011 exercised a different limit. Stock's remembered site 30 was already connected. Its award road 7 had no new expansion target, so that menu falls outside the frozen two-road shortlist. We also priced the pair explicitly, retaining 30 after edge 7 and pursuing 31 after edge 39. The vertices are adjacent, and both spending orders correctly returned zero probability of funding both. The values were 0.557 for retaining 30 and 0.502 for pursuing 31. This additional replay used the original outcome only for verification. [Already-connected site and mutually exclusive alternative](existing-site.json)

## Reproduction

With the pinned study checkout and project Python environment, the following commands replay the prior decisions and evaluate matched new boards. [Runner](study.py)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-destination-race/road-pairs
python "$lane/study.py" run --stage archive --workers 2
python "$lane/study.py" run --stage screen --workers 3
python "$lane/study.py" check --stage screen
python "$lane/study.py" replay --stage screen
python "$lane/audit.py" check --stage screen
python "$lane/existing_site.py" check
python "$lane/site20.py" check
```
