# Midgame switches between the planner and Knight/city

The midgame rule gained two wins over keeping the current strategy
across 112 paired continuation samples in board cross-fitting. All 14
recommended changes were from Knight/city to the guarded planner. The
rule won 40 of 112 samples. The planner fixed at each root won 41.

## Calibration design

Each of the 28 calibration boards, `169191000`–`169191027`, supplies one
rotating focal seat. Sixteen boards use three heuristics and twelve use
a mixed table with one heuristic and two different fixed specialists.
Raw setup starts on 16 boards. The first-settlement recipe starts on the
other 12. The two incumbent continuations share each exact completed
setup and the same prefix chance seed. They both use the shared
certified immediate-win guard.

Each incumbent plays normally until its first actionable own post-roll
decision at or after a predetermined turn. The targets are 16, 28, 40
and 52, with seven boards assigned to each. A root must include end turn
and a genuine alternative. Free-road prompts, forced actions and
already-proved winning routes are ineligible. One root is retained per
incumbent and board.

From each root, the runner copies the corrected engine, opponent
state, and public decision state. The guarded planner and guarded
Knight/city each finish the game under two prespecified future chance
seeds. Both continuations receive identical dice at corresponding
turns and the same shuffled remaining development deck at the root.
Each branch chooses its own original menu actions. The exact focal
observation, menu indices, terminal win labels, and dice are stored in
the [paired branch archive](../../../runs/joint-strategy/pivot/rows.json.gz).

## Model and safeguards

The target is the mean terminal-win difference for the two paired
Knight/city-minus-raw branches. A ridge regression fits an
unpenalized intercept and seven bounded public features with an L2
penalty of 4. The features cover Largest Army progress or defense,
city and development purchase deficits from the focal hand,
production balance under the current robber, settlement access with
at most one additional road, publicly contested access, and the leading score.
Development readiness assumes a purchase remains possible unless
observed purchases prove that the supply is exhausted. Rival
development-card types and the realized future deck are unavailable
to the router.

Board cross-fitting holds out both roots and both future streams
from the predicted board. The fit measures prediction uncertainty
with a delete-board jackknife within its own training boards. A switch
requires a predicted gain above eight percentage points and one
estimated standard error. The in-game router also waits at least
three of its own turns between switches and requires the signed
prediction to move by at least 20 percentage points since the last switch.
It considers the first eligible decision of each own turn from turn
16 and leaves proved winning positions with the active strategy.
Every choice delegates to its guarded fixed strategy. Rollout
records include the starting and active strategies, each eligible
check, the signed estimate and standard error, and each switch or
reason for staying.

## Board cross-fit results

All 56 roots produced complete labels under both candidates and both
future streams, for 224 resolved games. Roots ranged from turn 16 to
70, with a median of 40. No sampled checkpoint required skipping a
proved win. The same settlement and chance prefix produced an identical
root under both starting strategies on three boards. At the other
roots, both candidates were still tested from each copied position.
Their first actions differed at 24 roots.

| Starting strategy | Roots | Switches | Wins keeping strategy | Wins with pivot | Paired stream gains and losses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Raw | 28 | 0 | 22/56 | 22/56 | 0 and 0 |
| Knight/city | 28 | 14 | 16/56 | 18/56 | 5 and 3 |
| Both | 56 | 14 | 38/112 | 40/112 | 5 and 3 |

The net change was +1.79 percentage points with a descriptive 95%
board-bootstrap interval of −2.68 to +6.25 points. Keeping the same
strategy was an improvement over fixed Knight/city (33/112). Fixed raw
won 41/112. Four recommended roots gained wins across the two streams,
two lost wins, and eight tied. The eight-point deadband held the
strategy in 29 roots and the rule preferred the incumbent in 13. The
standard error did not block any additional switch. The 42 retained
roots contained nine individual streams that would gain a win and
thirteen that would lose one if switched automatically.

| Table | Roots | Switches | Wins keeping strategy | Wins with pivot |
| --- | ---: | ---: | ---: | ---: |
| Three heuristics | 32 | 9 | 20/64 | 21/64 |
| Mixed | 24 | 5 | 18/48 | 19/48 |

The four checkpoint groups had 1, 3, 5 and 5 recommendations, from
earliest to latest, with net win changes of +1, +1, −1 and +1. The
largest fitted terms favored Knight/city when ore and wheat production
was strong relative to wood and brick, and favored raw when good
settlement sites were reachable. These coefficients are associations
within the sampled roots.

On board `169191001`, seat 1 had four wood, two brick, and no wheat at
turn 31. Raw built a road and then three settlements in the stream it
won, reaching ten VP. Knight/city began with a bank trade and finished
at four VP in the same stream. On board `169191021`, seat 1 had four
brick, two sheep, and two wheat at turn 43. Raw ended the turn.
Knight/city traded and reached ten VP with three city upgrades in the
stream where raw finished at eight.

## Reproduce

Use the locked environment from the repository root.

```sh
PYTHONPATH=src python -m tools.midgame_pivot_study \
  --workers 2 --out runs/joint-strategy/pivot
```

The [intent](../../../runs/joint-strategy/pivot/intent.json) records the
source hashes and calibration boards. The
[frozen model](midgame-router-frozen.json) combines all calibration
boards. Its SHA-256 is
`85e9a961691197925b571625e9364f043baaf27cbbc5f5a72f8d37051e7d081b`.
The [cross-fit report](../../../runs/joint-strategy/pivot/summary.json)
contains results by starting strategy, opponent table, setup, and
checkpoint. The cross-fit replay applies at most one strategy change
per sampled root. The fresh full-game evaluation measures repeated use
of the router and its safeguards.

The verification pass reloaded public observations to rederive all 56
feature rows and checked the 224 winner labels and paired dice.
It refit the frozen model and cross-fit predictions exactly, checked
that none of the calibration boards appeared in the fresh panel, and
replayed all eight branches on board `169191009` with the same outputs.
[Verification receipt](../../../runs/joint-strategy/pivot/verification.json)
