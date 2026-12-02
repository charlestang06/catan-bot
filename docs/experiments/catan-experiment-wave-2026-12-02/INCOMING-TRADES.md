# Incoming trades and the proposer's scoring opportunity

The candidate kept the current planner's ordinary actions and accepted
no trade that the current planner rejected. It estimated the opportunity
created by an offer from the recipient's view. Up to 96 evenly spaced
resource compositions obey the proposer's public total, visible resource
bounds, cards promised by the offer, and finite resource supply.
Each composition is compared before and after the trade for a city,
connected settlement, or single build that takes Longest Road. Sample
shares are approximate, uncalibrated measures of support. The control
veto rejected all incumbent accepts from proposers on eight or more
visible VP.

## Offer branches

Eight audit boards, four seats each, produced 112 incoming offers.
Of these, 104 were affordable and the current planner accepted 72.
The build-aware veto changed one and the score veto changed two.
We sampled 30 offers across these categories and controls, and ran
accept and reject from each exact pending offer for two common starting
chance streams. Rival gains were measured through the proposer's turn,
and focal gains through the next focal turn or earlier termination.

The build-aware veto correctly flagged the focal offer on board
169040006, seat 2. The proposer offered ore for brick with eight visible
VP. Accepting funded settlement 52, a ninth public point and an immediate
win in the simulator. Rejecting left the proposer at eight visible
points when they ended the turn. The result held in both audit streams.
The score veto caught this same offer and a second offer where the
proposer won under both responses. These are two chance continuations of
one intercepted winning offer, and do not supply two independent examples.

## Fresh offer-enabled pilot

Each focal arm played 48 games, four seats on each of 12 disjoint boards
against the same three heuristic opponents. Every game resolved.

| Response | Wins / 48 | Mean final VP | Offers received | Accepted |
| --- | ---: | ---: | ---: | ---: |
| Incumbent | 14 | 7.50 | 186 | 122 |
| Score veto | 14 | 7.50 | 186 | 119 |
| Build-aware veto | 14 | 7.50 | 186 | 121 |

All 12 paired board win differences were zero. Under this fixed incoming
offer generator, the build-aware filter encountered one verified tactical
use, and affected too few decisions to improve the pilot result. Richer
offer generation would be a different experiment with different support.

Run `tools.incoming_trade_study` as a module with `PYTHONPATH=src` and
the locked environment. Its `audit` and `pilot` stages write their
source and engine bindings, exact board rows, and result summaries.
The local evidence is at `runs/first-wave/trade/`. The policy reads the
players' public VP rather than any unrevealed victory cards, and the
private simulator state appears only in the branch evaluator.
