# Race to ten and self-supervised forecasting

The race-to-ten planner finished the 144-game pilot. It gained three wins
against each control, one short of the four-win gate. The independent
confirmation and matched student fits stayed closed. The self-supervised
forecast completed on its separate board split.

## Teacher pilot

Each arm played every focal seat on each of 12 fresh boards against the same
three persistent heuristic opponents. Every game used corrected road topology,
the standard victory target and legal bank trades, with no domestic offers.

| Focal arm | Wins / 48 | Mean final VP |
| --- | ---: | ---: |
| Race to ten | 15 | 6.73 |
| Current planner | 12 | 6.40 |
| Trading heuristic | 12 | 7.19 |

The gain was 6.25 percentage points over each control. The whole-board
bootstrap intervals were −8.33 to +18.75 points versus the current planner and
−6.25 to +18.75 versus the heuristic. The teacher changed 104 decisions on
its own trajectories. The largest changes included 23 road-to-pass, 19
bank-trade-to-pass, 18 different bank trades, and 14 road-to-bank-trade. Its
pooled decision p95 was 15.37 ms versus 8.39 ms for the current planner.

An independent corrected-engine replay reproduced the winners, game lengths,
and termination status of all 48 teacher games. It checked 1,160 legal
city, settlement, road, and Knight actions by stepping isolated copies of
the game. There were 33 immediate winning actions across 15 decisions.
The teacher took a winning action in all 15.

The blind reviewer preferred the teacher's initial action in 14 of 32
changed decisions, the current planner's in seven, tied six and marked five
uncertain. All 64 reviewed roots were legal. The review flagged three
strategic concerns for the teacher, including passing from eight VP with
an affordable city and 12 cards in hand. A second corrected-engine
replay verified two four-action wins from the exact sampled states.

- **Race-22.** The teacher opened with the right trade at eight VP.
  It built a city and passed at nine. Two trades and two roads instead
  secure Longest Road and ten VP. Its original ranking missed that route.
- **Race-31.** The teacher took Longest Road at seven VP. Its ranked
  route traded sheep twice for wheat and upgraded a city to reach ten.
  During play it bought a development card after each trade and passed at
  nine. Replanning abandoned the winning route it had already found.

The planner compares up to six original menu roots across 24 common dice
streams and two rival scenarios over six future own turns. It uses current
public bank bounds for same-turn routes and an estimated bank for future
rolls. The robber stays fixed in forecasts. Rival scores advance at one
point per round or two rounds and contested sites close based on geometric
reachability. Future bank estimates are built after each root, so they can
imply different pre-action compositions and confound close trade choices.
Same-turn route construction is greedy beyond the first action and supports
only one additional road on settlement expansion routes.

## SSL forecasts

The corrected simulator resolved 320 raw-planner and frozen-student games
across 32 training boards and eight calibration boards. The public histories
contained 29,975 chronological decisions and 14,097 eligible forecast rows.
The model took 128 optimizer updates. Metrics below average boards equally.
The diagnostic TRAIN frequency control predicts one fixed distribution per
target using the observed training rows. All columns use the same DEV rows.

| Target | SSL Brier ↓ | Dice and geometry | TRAIN frequency |
| --- | ---: | ---: | ---: |
| Next own point-build opportunity | 0.24821 | 0.26537 | 0.24700 |
| Contested site still open or already secured | 0.08010 | 0.15467 | 0.08145 |
| Rival gains a public point | 0.2442 | 0.40515 | 0.24344 |
| Rival wins before next own turn | 0.0520 | 0.03748 | 0.04428 |

The site target checks the observed settlement distance rule or own occupancy.
It does not certify that the same approach road survives. The point target
checks a legal direct build or a build unlocked by one exact bank exchange.
The rare rival-win target was worse than both controls.

Eight real-state trade-versus-pass pairs used four shared future chance
seeds per candidate, for 64 short continuations. Two pairs had measurable
differences in next-turn build opportunity on those four draws. Both
favored passing. SSL agreed on direction in both and estimated shifts of
only about 0.3 and 0.5 percentage points. Point-opportunity Brier was 0.1972
for SSL and 0.1915 for the analytic forecast on these branches. These
small paired samples show weak response to the action, despite improvements
over the analytic baseline on several factual targets.

## Reproduction and artifacts

The local experiment directory is `runs/race-to-ten-ssl/`. `pilot/` stores
the intent, all board journals, the blind decision packet and reviewed result.
`forecast/` stores the train/dev captures, calibration summary, paired audit,
and transferable backbone. The locked environment and plan are the inputs to
the [implementation plan](../../superpowers/plans/2026-12-02-race-to-ten-ssl.md).

The entry points are `tools.race_teacher_study`, `tools.race_ssl_study`,
`tools.race_distill_study`, and `tools.race_student_games`. Run them as
modules with `PYTHONPATH=src` and the pinned Python environment. The fit runner
requires a qualified confirmation, verifies the frozen teacher source and
public TRAIN capture digests, then fits both students with matched labels and
updates. SSL histories remove sampled belief moments. The teacher pilot used
the simulator's original player observations, so the incumbent's view-based
tie breaks can differ during distillation. A later student comparison should
check that difference before claiming exact teacher behavior.

The exact-win replay is in `pilot/exact-win-audit.json`. It supersedes the
pilot's initial immediate-win check, which used a legacy public feature
helper. The two multi-action replays are in `pilot/winning-route-audit.json`.

Verification ran 1,873 passing tests, two skipped tests and 48 passing
subtests. Five pre-existing public fact replay tests still reject their
fixture's old simulator source hash. The focused engine and race suite
passed all 89 tests.
