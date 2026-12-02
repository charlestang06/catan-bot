# Destination-aware road planning

Destination scoring and guarded raw each won **12 of 48** matched
games. The score redirected paid roads toward named settlements, and
eight of 33 tracked destinations were settled within four own turns.
That conversion rate and the win result fell short of the persistence
criterion.

## Policy

The experimental score names a settlement vertex one to three vacant
roads away. It enumerates the public routes from the focal network,
stops at rival buildings, excludes occupied roads and spacing-blocked
sites, and respects the remaining road and settlement stock. It also
values already connected sites as direct alternatives to building more
roads.

A projected site is priced in remaining roads and the settlement
recipe. The score estimates how many rolls the remaining hand,
production pips and owned port rates would need to fund that cost.
It values the site's own pips, production of scarce resources, and the
improvement in port rates on likely production. A rival that can reach
the site or a legal adjacent settlement sooner reduces its value. The
discount uses public rival stock, resource count and route distance.

Each turn projection gets the difference between its best named
destination value and the root's best destination value. The raw
planner's existing point, production and hand score stays in the
comparison, so a trade, another build or saving resources can compete
with the road. The shared immediate-win guard runs before that search.
The actor recalculates destinations from the current legal observation.

## Matched trial

The panel uses boards `169199000`–`169199011` and all four focal seats.
Even boards use three persistent heuristics. Odd boards use a
heuristic, the fixed finish portfolio and the fixed expansion
portfolio. Guarded raw and destination share the exact raw setup,
standard corrected ten-point rules, no domestic offers and the same
chance stream within each seat match. A stream uses common rolls by
turn, a common development deck shuffle and matched robber theft
randomness by turn and occurrence.

The audit recomputes raw on each destination-arm menu that reaches the
scorer. An advancing change is a different paid road that shortens the
chosen projected route to the named settlement immediately. Multiple
road choices toward a currently tracked site share one commitment.
Conversion requires settling that exact site within four own turns.
The audit records a blocked site, an expired opportunity or the end
of the game when the commitment remains unconverted.

The persistence criterion, set before the panel, requires at least
eight advancing commitments over at least six games, at least half
converted in four own turns, and four or more net paired wins with a
positive lower bound from the 95% board bootstrap.

## Results

| Arm | Wins / 48 | Mean final VP | Paid roads | Maritime cards given | Settlements built | Cities built |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Guarded raw | 12 | 6.90 | 268 | 1,016 | 82 | 56 |
| Destination | 12 | 6.77 | 257 | 1,022 | 85 | 55 |

Destination gained three matched wins and lost three. The win-rate
difference was 0.00 percentage points, with a 95% board interval of
−10.42 to +10.42 points. Mean final VP changed by −0.13, with an
interval of −0.58 to +0.33 VP. It won 3/24 against three heuristics
and 9/24 against the mixed lineup. Raw won 5/24 and 7/24 on those
two board groups.

The destination evaluator scored 850 of 967 eligible decisions.
The chosen action changed on 78 exact menus in 33 games. Forty-one
changes redirected a road to another edge, and one chose a road
over a maritime trade. Forty of those 42 shortened the route to
the intended settlement. The other changes included 11 choices of
a different settlement site and 25 maritime choices. Total paid
road spend fell by 11 wood and 11 brick. Among games with a build,
median simulator turn of the first settlement was 42.5 for
destination and 42 for raw. The first-city medians were 50 and 49.5.

The advancing changes tracked 33 distinct destinations in 26 games.
Twelve were one road away at the change, 20 were two roads away,
and one was three roads away. Eight were settled within four own turns
(24.2%), four each from the one- and two-road groups. Seventeen
expired and eight remained open when the game ended. The player
eventually settled 21 of the 33 named sites. The four-turn conversion
and win criteria both failed, so the reserved persistence panel
`169199100`–`169199111` stayed unopened.

## Exact decision audits

Both audits restored the treated game's unchanged setup and exact
legal root. Each branch then used guarded raw after its first
action. These examples were selected from observed target conversions.

- On mixed board `169199001`, seat 0, the destination arm built
  edge 59 in place of raw's edge 2. This cut its path to vertex 47
  from two roads to one. The remaining recipe fell from three
  wood, three brick, one sheep and one wheat to two wood, two
  brick, one sheep and one wheat. The destination branch settled
  vertex 47 three own turns later and lost with six VP. The raw
  branch settled vertex 9 and lost with eight VP.
- On heuristic board `169199004`, seat 2, the arms chose edges
  2 and 1 respectively. Edge 2 shortened the route to vertex 4
  from two roads to one. The destination branch settled vertex 4
  four own turns later and lost with five VP. Raw lost with four.

An independent archive check reproduced all 48 paired endpoints,
the 78 changed-action records, the two exact audit roots, and 4,230
matched rolls. All 15 unchanged pairs had identical full action-trace
digests. The focused suite passed 83 tests and 28 subtests. Ruff
lint and format checks passed.

## Reproduce

```sh
PYTHONPATH=src python -m tools.destination_roads_study \
  --workers 2 --out runs/multi-plan-wave/roads
```

The archive records the source, exact setup and changed actions,
action-trace digests, matched outcomes, target follow-through, and two
paired exact-root audits.
