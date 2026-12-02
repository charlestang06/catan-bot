# Two-turn strategy pivots

The fitted rule favored temporary moves from Knight/city to guarded
raw. In board cross-fitting it gained three wins over keeping the
incumbent, on 84 paired continuation samples. All 15 recommendations
started from Knight/city. On the standalone holdout, the raw-start
router made zero changes. The Knight/city-start router made 61
changes and won one fewer game than fixed Knight/city.

## Calibration design

Boards `169195000`–`169195027` supplied one rotating seat and two
prefixes each, one from guarded raw and one from guarded Knight/city.
They shared the setup and prefix chance stream. Sixteen boards used
three heuristics and twelve used a mixed opponent lineup. The first
settlement used the fixed recipe on twelve boards and raw on sixteen.

Starting at a staggered checkpoint (turn 16, 28, 40 or 52), the runner
checked the first actionable own post-roll decision on each turn. A
root required different exact actions from both strategies and at
least one public economic opportunity.

- A legal city or settlement, or a maritime trade that would fund one.
  A separate feature flags builds newly affordable from the current
  roll's visible production.
- A contested site within one road and a settlement cost within two
  cards, with a road, trade or settlement among the two choices.
- A Knight or development purchase in a public Largest Army race.
  The focal player must be within one Knight of a claim, counting held
  Knights, or have a plausible public challenger for the award.

Already-proved wins, forced prompts, and observations with the same
action from both strategies were excluded. Each prefix supplied its
first qualifying root. An episode could end before finding one.

At each root the runner copied the corrected state and opponent
memory. The incumbent and intervention each finished the game under
the same two new chance streams. The intervention used the alternative
from the root through the end of its next own turn. It restored the
incumbent before acting on its third own turn. The shared immediate-win
guard applied throughout both continuations. Branches saw matched
dice and the same remaining development deck order at the root.

## Frozen policy

The model predicts the paired terminal-win improvement of making the
two-turn change. It uses an intercept and seven features measuring
switch direction, immediate point-build preference, newly affordable
builds, contested access, Largest Army progress or defense, current
production and rival scores. Ridge regression used penalty 5. The
board cross-fit held out both prefixes and both streams together.
A delete-board jackknife estimates uncertainty from the training
boards in each fit.

Entry requires a predicted improvement greater than both six
percentage points and one standard error. A live intervention has
the same two-own-turn duration and restores before any decision on
the following own turn, including a pre-roll Knight decision. The
next entry must wait two own turns from restoration. The journal
records the public opportunity, both proposed actions, the action
actually played, and the scheduled and actual restoration.

## Calibration results

Of the 56 prefixes, 42 reached a qualifying checkpoint. The other 14
ended before one appeared. Qualifying roots ranged from turn 18 to
108, with a median of 55.5. Their tags included 25 point-build
opportunities, 22 contested sites, four newly affordable builds,
and one Largest Army case. A root can have multiple tags.
Across 84 alternative branches, 78 restored on schedule. Six games
ended during the intervention.

| Prefix incumbent | Roots | Recommended entries | Wins keeping incumbent | Wins with the rule | Wins always intervening |
| --- | ---: | ---: | ---: | ---: | ---: |
| Guarded raw | 22 | 0 | 18/44 | 18/44 | 17/44 |
| Knight/city | 20 | 15 | 9/40 | 12/40 | 15/40 |
| Both | 42 | 15 | 27/84 | 30/84 | 32/84 |

The three net wins correspond to +3.57 percentage points. The
descriptive 95% board-bootstrap interval was −2.63 to +10.71 points.
Recommendations gained five stream wins and lost two. Cases where
the gate kept the incumbent contained seven gains and five losses
under forced intervention. The net gains were one on three-heuristic
tables and two on mixed tables.

On mixed board `169195005`, seat 1 could buy a development card or
settle at turn 51. Switching from Knight/city to raw took the
settlement, restored Knight/city on schedule, and won both streams.
Staying with Knight/city finished at eight and five points. On board
`169195002`, the change chose a different legal settlement vertex at
turn 64. It lost in the stream where keeping Knight/city reached 10 VP,
finishing at six.

## Standalone holdout design

The frozen raw-start router and the guarded raw planner replay the
same setup and chance stream in all four seats of boards
`169195100`–`169195111`. Six boards use three heuristic opponents and
six use the mixed lineup. The terminal comparison treats the board
as the resampling unit. A zero-entry game must reproduce the raw
trace, and every recorded trigger and restoration must match the
actual action. The raw-start comparison was specified before
calibration. The direction chosen in calibration prompted a separate
Knight/city-start sensitivity on the same holdout boards, using the
unchanged model and a matched guarded Knight/city control. The
sensitivity was declared before inspecting holdout outcomes.

## Raw-start holdout results

Both policies won 12 of 48. The router scored 119 public
opportunities and entered zero times. Every paired match had
identical full action traces, winners, final points and step counts.
Both policies won five on the three-heuristic tables and seven on
mixed tables.

## Knight/city-start sensitivity results

| Opponents | Pairs | Fixed Knight/city wins | Two-turn pivot wins | Gains and losses | Entries |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three heuristics | 24 | 4 | 3 | 1 and 2 | 24 |
| Mixed | 24 | 8 | 8 | 2 and 2 | 37 |
| Combined | 48 | 12 | 11 | 3 and 4 | 61 |

Mean final points rose from 7.00 to 7.29. The change in wins was
−2.08 percentage points with a descriptive 95% board-bootstrap
interval of −12.50 to +8.33 points. The router entered in 35 games.
All 61 entries restored the original strategy before its third own
turn. Entries carried point-build tags 34 times, contested-expansion
tags 33 times, and Army-pressure tags five times.

## Reproduce

Use the locked environment from the repository root.

```sh
PYTHONPATH=src python -m tools.short_pivot_study \
  --workers 2 --out runs/short-pivot-wave/pivot
PYTHONPATH=src python -m tools.short_pivot_holdout \
  --model runs/short-pivot-wave/pivot/frozen.json \
  --workers 2 --out runs/short-pivot-wave/pivot-holdout
PYTHONPATH=src python -m tools.short_pivot_holdout \
  --model runs/short-pivot-wave/pivot/frozen.json --incumbent knight_city \
  --workers 2 --out runs/short-pivot-wave/pivot-knight-holdout
```

The [frozen model](short-pivot-frozen.json), paired public roots,
game results, and source bindings are stored with the study.
The model SHA-256 is
`aacefdae74232e4d222991dbc3d9ec884e3b427d7135ae462c630884dd582c91`.
[Calibration archive](../../../runs/short-pivot-wave/pivot/rows.json.gz)
[Raw-start standalone games](../../../runs/short-pivot-wave/pivot-holdout/rows.json.gz)
[Knight/city-start standalone games](../../../runs/short-pivot-wave/pivot-knight-holdout/rows.json.gz)

The original game collection retained the legal menu and omitted the
public resource-belief summaries. The planner's fallback can use
those summaries to choose between actions. Prefix replays recovered
the complete public observations and rechecked every recorded
candidate action before using the original terminal labels. The
corrected runner archives the complete public view by default.
[Collection manifest](../../../runs/short-pivot-wave/pivot/collection-intent.json)
[Verified calibration manifest](../../../runs/short-pivot-wave/pivot/intent.json)

Verification reloaded every calibration root, refit the model and
board-held-out predictions exactly, and replayed all eight branches
on a mixed board byte for byte. The 192 standalone games were
validated against their winner labels, coupled dice and restoration
journals. The calibration, standalone and crossed-factorial board
ranges are disjoint. [Verification receipt](../../../runs/short-pivot-wave/pivot/verification.json)
