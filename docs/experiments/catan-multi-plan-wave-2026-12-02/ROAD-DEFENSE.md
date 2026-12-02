# Longest Road defense with minimum spend

The minimum-spend policy built fewer paid roads while holding the
award than the fixed buffer, 36 versus 59. It won two of 24 games.
The fixed buffer won five, and ordinary play won four. Exact
turn replays showed that a single paid road can preserve the award
against a credible takeover or settlement cut.

## The three policies

All policies use the road portfolio's normal economy and share the
certified immediate-win guard. The study changes the behavior of the
player who already holds Longest Road.

- **Ordinary** removes the held-award buffer. Roads can still advance
  settlements, and the portfolio can still claim an unheld award.
- **Fixed** uses the existing strongest-rival-plus-three target when
  the rival trail is close.
- **Minimum** uses the fewest net hand cards across verified current
  routes that cover all credible threats. It searches for a defensive
  settlement or up to three actions involving roads and settlements,
  with at most one exact menu exchange as the first action.
  If full cover is unavailable, it can take the least expensive route
  it found that prevents a projected game-winning takeover.

Minimum defense considers the current exact menu and rechecks
subsequent intentions using the shared public transition rules.
The study limits the search to 192 queue entries. Among routes
that spend the same number of cards, it prefers fewer actions.
A paid road costs two cards and an exchange costs the number of
cards given minus the single card received.

## What counts as a threat

Every rival is evaluated on their next scheduled turn. The model
checks up to two connected road placements and an optional reachable
settlement at an interior vertex of the incumbent's road network.
Edge-simple trail search accounts for bridges and for buildings that
stop another player's path. A rival must exceed the incumbent's
length to take Longest Road directly. A settlement can also reduce
the incumbent's trail below five, revoke the award, or transfer it.

Funding combines public resource-count totals, the belief bounds,
and a representative whole-card hand within those bounds. The model
uses the known board, current robber and exact two-dice probabilities
for one to three rolls before the rival moves. It weights the
lower-bound hand at 40% and the representative hand at 60%.
A route qualifies at a funding score of 0.35. The model credits
one exchange at an existing port or the bank only when the donor
has surplus and the receiver has a public bank floor after reserving
maximum intervening production. The score ranks plausible funding
under these assumptions. It omits hidden development effects, live
robber changes, discards, and combinations of attacks by multiple rivals.

A route receives higher priority when its award recipient would reach
10 VP from public points and can act before the defender's next turn.
This includes a rival's settlement point when they take the award.
A third player who already acted that round is treated as an ordinary
award loss even if the cut gives them ten public points.

The root-bound `defense_evaluator(view)` can contribute the same risk
to the shared planner's position score. It rechecks the candidate
shape against the credible routes and subtracts the largest remaining
risk. Its weights are 240 score points for a full-confidence award
loss and 600 for a game-winning takeover. The ordinary planner gives
100 score points per VP.

## Matched games and exact replay

Boards `169200000`–`169200011` used two rotating focal seats each.
Six boards faced three heuristics and six faced a mixed lineup.
Each assignment shared the snake setup, the roll and steal streams,
and the development deck order at setup. All three arms continued
to a real winner. Whole-board bootstrap intervals preserve the
pairing and seat dependence.

The ordinary arm also supplied held-award snapshots. The audit
retained the first observed case in each board's available
categories covering ties, credible threats, game-winning takeovers,
cuts, and fixed-buffer spending without a credible threat. Each exact
root was rerun under all three choices to the next own turn or a
terminal win. The audit separately played minimum-defense sequences
through their actual menus and checked rival road geometry using a
copied corrected engine board. A live witness tried the rival route
on the next matching turn with the real menu and an optional exact
funding exchange. These witnessed routes illustrate modeled
possibilities conditional on the sampled dice and actions.

## Full-game results

| Policy | Wins / 24 | Mean final VP | Awards held at finish | Paid roads while holding | Net cards spent while holding | Cities | Settlements |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary | 4 | 6.25 | 11 | 25 | 526 | 28 | 26 |
| Fixed buffer | 5 | 6.00 | 10 | 59 | 572 | 28 | 23 |
| Minimum spend | 2 | 6.00 | 9 | 36 | 545 | 27 | 25 |

Minimum spend issued 16 explicit defense actions costing 34 net cards.
Against the fixed buffer, it gained one paired win and lost four.
The difference was −12.50 percentage points with a descriptive 95%
board-bootstrap interval of −33.33 to +4.17 points. Against ordinary,
it gained one paired win and lost three, a −8.33 point difference
with an interval of −25.00 to +8.33 points. Minimum spend won two
games against three heuristics and zero against the mixed table.
The fixed buffer won two and three, and ordinary won one and three.

## Exact-root results

The 20 roots included eight ties, seven credible threats and 11
instances where the fixed buffer chose a road or trade without a
credible threat. Categories overlap. Five model-selected minimum
sequences were replayed through the exact original menus. The
corrected engine confirmed all eight representative threat geometries.
Seven could be executed through the real rival menus after the
sampled rolls. One lacked funding in that replay.

| Policy | Awards held at next own turn or terminal | Rival wins by that boundary | Net cards spent in the audited own turns |
| --- | ---: | ---: | ---: |
| Ordinary | 18/20 | 2 | 69 |
| Fixed buffer | 19/20 | 1 | 83 |
| Minimum spend | 19/20 | 2 | 76 |

On board `169200005`, seat 2 held a tie at turn 52. The rival's next
paid road reached seven. Fixed and minimum each spent two cards
to extend and retained the award. Ordinary traded and lost the
award, ending the round at three VP. On board `169200001`, seat 0
had no credible threat at turn 38. Fixed spent two cards on a road.
The other policies ended the turn. All three still held the award
at six VP when the next own turn began.

The natural panel supplied road takeovers and ties. In a separate
configured corrected-engine fixture, a reachable settlement cut
reduced a five-road trail to four and removed the award. One legal
paid road preserved a trail of at least five through the same
cut. Tests also cover a bridge that adds two trail segments,
funding through an existing port, and whether the recipient of a
cut-induced transfer still has a turn in which to win.

## Reproduce

Run in the locked environment from the repository root.

```sh
PYTHONPATH=src python -m tools.road_defense_study \
  --workers 2 --out runs/multi-plan-wave/road-defense
```

[Source-bound study intent](../../../runs/multi-plan-wave/road-defense/intent.json)
[Exact roots and matched games](../../../runs/multi-plan-wave/road-defense/rows.json.gz)

Verification rederived the decisions and minimum routes from all 20
public observations. It checked 72 game labels, 60 exact menu
branches and 79 source hashes. All six games and three roots on
board `169200001` replayed byte for byte.
[Summary](../../../runs/multi-plan-wave/road-defense/summary.json)
[Verification receipt](../../../runs/multi-plan-wave/road-defense/verification.json)
