# Knight/city start and the midgame pivot

Calibration recommended 14 switches from Knight/city to raw and none in
the opposite direction. This sensitivity gave the frozen pivot that initial
goal in every game. It reused the 64 fixed Knight/city controls from the
factorial schedule on boards 169193000–169193015. Each board supplied all
four focal seats and faced its preassigned heuristic or mixed table. The
control and pivot both used raw placement, guarded Knight/city at the
start, the corrected standard simulator, and the same keyed chance tape.
Domestic offers were disabled.

The sensitivity source was committed at `68988940` and its pivot bytes
and control packet hashes were bound before the official run. A pairing
preflight had launched the first listed assignment before the commit.
Its output was read after the freeze, and the official run reproduced
that assignment. The sensitivity uses the calibration choice and does
not use the routed factorial results.

## Matched results

All 64 sensitivity games resolved. The pivot gained four wins and lost eight
against the fixed Knight/city control. All board intervals included zero.

| Opponents | Wins fixed / pivot | Gains / losses | Pivot win difference, 95% board interval | Final VP fixed / pivot | Executed switches |
| --- | ---: | ---: | ---: | ---: | ---: |
| Combined | 18 / 64 · 14 / 64 | 4 / 8 | −6.25 pp [−17.19, +4.69] | 6.797 / 6.688 | 39 |
| Three heuristics | 8 / 32 · 9 / 32 | 3 / 2 | +3.13 pp [−6.25, +12.50] | 6.375 / 6.688 | 13 |
| Heuristic, finish, expansion | 10 / 32 · 5 / 32 | 1 / 6 | −15.63 pp [−31.25, 0] | 7.219 / 6.688 | 26 |

Each switch changed Knight/city to raw and occurred in a distinct game.
The 25 games without a switch reproduced the exact setup, rolls, action
trace, winner, and final VP of the original control. The two table
subgroups use different eight-board subsets of the factorial schedule.

On heuristic board 169193002 in seat 0, the policy switched to raw at turn
34. Its predicted raw advantage was 11.8 percentage points with a 6.2-point
standard error. The fixed arm lost with seven VP and the pivot won with ten.
On mixed board 169193003 in seat 1, it switched at turn 43 with a predicted
raw advantage of 9.5 points and an 8.2-point standard error. The fixed arm
won with ten and the pivot lost with seven. Keep the pivot experimental.

## Reproduction

The ignored `runs/joint-strategy/knight-start/` archive binds the original
control packets, source files and frozen pivot bytes. It saves the 64
matched pairs with exact setups and switch records. Verification checked
all packet hashes, reproduced the aggregate results and saved model
predictions, and compared 5,951 shared rolls. All 17 focused tests and Ruff
passed.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.joint_knight_start_study --workers 2 --factorial runs/joint-strategy/factorial --model runs/joint-strategy/knight-start/frozen-pivot.json --out NEW_DIR
```
