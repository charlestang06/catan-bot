# Recipe openings, robber victim choice, and competing road plans

Recipe placement supplied the clearest signal in the first panel. The
recipe and robber stack led that panel with 75 of 192 wins. In the fresh
planner panel, the stack won 25 of 96 and the version with both road scores
won 24. Their results varied across opponent lineups. The experiments
support keeping recipe placement as a challenger for future comparisons
and keeping the combined road scorer experimental.

## Opening and robber comparison

| Policy | Mixed wins / 96 | Three heuristics wins / 96 | Total / 192 | Mean final VP |
| --- | ---: | ---: | ---: | ---: |
| Guarded raw | 29 | 27 | 56 | 6.95 |
| Recipe at both initial settlements | 36 | 37 | 73 | 7.69 |
| Victim selection on the existing robber tile | 27 | 30 | 57 | 6.97 |
| Recipe and victim selection | 38 | 37 | 75 | 7.65 |

All four policies used the same corrected standard game and immediate-win
guard. Each of 24 fresh boards used all four focal seats against three
persistent heuristics and against a mixed heuristic, finish and expansion
lineup. Within an assignment, the arms shared roll and steal streams and the
initial development deck order. Domestic offers were disabled. The recipe
policy chose a legal settlement using its existing production and build
recipe score. Initial roads followed the standard policy from the resulting
position. The victim policy was the exact frozen same-tile rule.

| Mixed paired contrast | Wins gained / lost | Win-rate difference | 95% board interval |
| --- | ---: | ---: | ---: |
| Recipe vs raw | 18 / 11 | +7.29 pp | [−5.21, +20.83] |
| Victim vs raw | 2 / 4 | −2.08 pp | [−6.25, +2.08] |
| Recipe and victim vs raw | 22 / 13 | +9.38 pp | [−5.21, +26.04] |
| Recipe and victim vs recipe | 8 / 6 | +2.08 pp | [−5.21, +9.38] |
| Recipe and victim vs victim | 22 / 11 | +11.46 pp | [−3.13, +27.08] |

Recipe placement carried most of the observed improvement. It changed
106 first settlements and 153 second settlements across 192 assignments.
The victim rule changed 203 decisions from raw setup and 205 from recipe
setup. The earlier mixed pilot gained four wins on 48 pairs. Here the
victim rule lost two net wins on 96 raw-opening pairs and gained two
on 96 recipe-opening pairs. The mixed interaction estimate was +4.17
percentage points [−4.17, +12.50]. The rule for the next panel selected
the stack because it had the most mixed wins.
[Earlier victim trial](../catan-short-pivot-wave-2026-12-02/ROBBER-VICTIM.md)
[Opening and robber summary](../../../runs/multi-plan-wave/stack/summary.json)

Two exact opening replays kept the first settlement fixed. On mixed board
`169198004`, seat 1, the recipe's second placement raised combined wood
production from four to six pips and started with wood and brick in hand.
That branch won and raw finished at eight VP. On board `169198000`, seat 2,
the recipe added one brick pip and gained five-resource coverage, while
combined wood and sheep fell from 13 pips to six. That branch finished at
five VP and raw won. These examples show the value of testing specific
resource combinations through complete games.
[Opening replays](../../../runs/multi-plan-wave/stack/placement-audit.json)

Separate exact robber replays sampled one gain and one loss from the mixed
panel and forced each first changed victim across two common futures. The
choices changed the stolen resource in three of the four paired futures.
Both choices produced the same immediate ability to fund a point build,
focal point gains and leader point gains in each. The full-game effects on
those boards extend beyond the short replay window.
[Robber replays](../../../runs/multi-plan-wave/stack/victim-audit.json)

## Destination and award experiments

| Policy change | Control wins | Experimental wins | What changed |
| --- | ---: | ---: | --- |
| Name and fund a settlement or port one to three roads away | 12/48 | 12/48 | Changed 78 decisions. Eight of 33 named sites were settled within four own turns. |
| Pay the minimum to protect Longest Road from a credible takeover or cut | 5/24 | 2/24 | Paid roads while holding the award fell from 59 to 36. Ordinary play with the holder buffer removed won 4/24. |
| Defer a safe Knight while holding Largest Army | 11/48 | 11/48 | Changed five decisions on two turns. Both policies kept the same winner in every pair. |

The destination score values a complete route through the settlement and
accounts for production, ports and the chance of a rival claiming the site.
The paired win-rate difference was 0 points [−10.4, +10.4]. Two exact menu
replays reached the intended settlement, and all four branches lost. The
conversion rate and wins missed the predeclared gate for the persistence arm.
[Destination study](DESTINATION-ROADS.md)

The road-defense rule respects the holder's tiebreak and searches for rival
road extensions and settlement cuts. The minimum-spend rule retained the award
in 19 of 20 next-turn replays, matching the fixed buffer. On one board it saved
two cards by ending a turn with no credible threat. On another it matched the
buffer's one paid road and held the award while ordinary play lost it. Its
paired win difference against the buffer was −12.5 points [−33.3, +4.2].
[Longest Road study](ROAD-DEFENSE.md)

The Knight/city parent already defends against a tied rival who can overtake.
The new rule preserved Knights in paired futures. Its five changed decisions
produced identical full-game winners and final award ownership. This arm
uses the legal pre-roll Knight window and was evaluated separately.
[Largest Army study](ARMY-DEFENSE.md)

## Shared post-roll planner

The second panel used 12 new boards, four focal seats and both lineups. It
froze the recipe-plus-victim stack and crossed destination scoring with the
road-defense penalty. Both hooks receive the same legal projected turn.
Their adjustments are added to the existing score once. Destination value
competes with building elsewhere, trading and keeping cards for a later
turn. The road-defense penalty raises the value of removing credible
threats. The standalone rule separately searches for the minimum spend.
All six arms used the same certified immediate-win check.

| Policy | Mixed wins / 48 | Three heuristics wins / 48 | Total / 96 | Mean final VP |
| --- | ---: | ---: | ---: | ---: |
| Guarded raw with raw setup | 12 | 10 | 22 | 6.86 |
| Fixed Knight/city with raw setup | 10 | 12 | 22 | 6.77 |
| Recipe and victim base | 9 | 16 | 25 | 7.22 |
| Base plus destinations | 11 | 12 | 23 | 7.16 |
| Base plus road defense | 9 | 15 | 24 | 7.20 |
| Base plus both scores | 12 | 12 | 24 | 7.20 |

| Paired contrast | Mixed difference and 95% interval | Three heuristics difference and 95% interval | Pooled difference and 95% interval |
| --- | ---: | ---: | ---: |
| Base vs raw | −6.25 [−20.83, +8.33] | +12.50 [−6.25, +29.17] | +3.13 [−10.42, +15.63] |
| Destinations vs base | +4.17 [−8.33, +14.58] | −8.33 [−14.58, −2.08] | −2.08 [−9.38, +5.21] |
| Defense vs base | 0.00 [0.00, 0.00] | −2.08 [−6.25, 0.00] | −1.04 [−3.13, 0.00] |
| Both scores vs base | +6.25 [−4.17, +16.67] | −8.33 [−14.58, −2.08] | −1.04 [−8.33, +5.21] |
| Both scores vs destinations | +2.08 [0.00, +6.25] | 0.00 [0.00, 0.00] | +1.04 [0.00, +3.13] |
| Both scores vs raw | 0.00 [−12.50, +12.50] | +4.17 [−16.67, +25.00] | +2.08 [−11.46, +15.63] |
| Both scores vs Knight/city | +4.17 [−6.25, +16.67] | 0.00 [−16.67, +16.67] | +2.08 [−9.38, +13.54] |

Win differences are percentage points. The interval from a sample with
identical pair outcomes collapses to zero. It describes the observed
resampling distribution on these boards. The combined scorer gained five
mixed wins and lost two versus the selected base. All four changed wins
against the heuristic lineup went in the other direction. Adding defense
to the destination scorer flipped exactly one mixed game to a win. The
mixed interaction estimate was +2.08 points [0.00, +6.25] and depends on
that one game.

Destination scoring changed the action trace in 71 of 96 matched games.
Defense alone changed six. The 576 outcomes used 114,759 post-setup engine
steps by sharing exact legal-action prefixes. Independent execution of the
same trajectories would take 201,698 steps, a 43.1% reduction. The runner
copies state and chance streams before different actions and records a digest
of each full action trace. [Shared planner summary](../../../runs/multi-plan-wave/cross/summary.json)

Three exact replay examples recovered the same root menu, chance stream,
full action trace and endpoint as the shared-prefix runs.

- On mixed board `169202002`, seat 3, the combined planner exchanged four
  wheat for brick and built road 43. It claimed Longest Road and reached
  seven VP. The base ended the turn, discarded four cards on the next roll,
  and built a settlement on its next turn. The combined policy won and the
  base finished at nine VP.
- On mixed board `169202001`, seat 3, the combined planner claimed
  Longest Road at two VP and added a second paid road. The base used its
  wheat to fund a settlement, then added another settlement and claimed the
  award with Road Building on its next turn. The base won and the combined
  policy finished at six VP.
- On mixed board `169202008`, seat 0, adding defense to destination scoring
  changed END to a three-ore-for-brick trade followed by a paid road at
  seven VP. The destination-only branch built a city the next own turn.
  Its full game ended at eight VP. The combined policy won.
  [Defense interaction replay](../../../runs/multi-plan-wave/cross/defense-interaction-audit.json)

## Reproduce and inspect the evidence

The five experiments score 1,608 complete arm outcomes across 72 distinct
boards. The counts exclude smoke tests and exact decision replays. Intervals
resample whole boards and keep all matched seats and opponent assignments
together. Wins are the primary endpoint. VP, action traces and short replays
help describe the mechanisms.

Run the opening comparison in a checkout of `f8ee8235` for the exact
recorded source hashes. In the final checkout, run the crossed planner
with the resulting stack directory. These commands use the environment
pinned by `uv.lock`. Each output directory must be new.

```sh
PYTHONPATH=src uv run --frozen python -m tools.opening_robber_stack_study \
  --out /tmp/catan-repro-stack --workers 3

PYTHONPATH=src uv run --frozen python -m tools.multi_plan_cross_study \
  --stack /tmp/catan-repro-stack --out /tmp/catan-repro-cross --workers 4
```

The five lanes retain their source bindings, exact matched outcomes,
and short replays. The verification receipt recomputes the opening
and planner summaries and reproduces the exact planner examples using
independent game continuations.
[Full evidence archive](../../../runs/multi-plan-wave/full-evidence.tar.gz)
[SHA-256 manifest](../../../runs/multi-plan-wave/STUDY-MANIFEST.json)
[Verification receipt](../../../runs/multi-plan-wave/verification.json)
