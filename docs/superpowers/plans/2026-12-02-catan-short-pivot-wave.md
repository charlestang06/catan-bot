# Second placements, temporary pivots, and robber victims

Run four experiments with the corrected standard simulator, the same
immediate-win guard, persistent opponents, exact legal actions, and
domestic offers disabled. Give matched arms the same keyed dice and
starting deck. Allow their actions to determine who receives a drawn
card and when a steal occurs.

| Worktree | Fresh board roles | Question |
| --- | --- | --- |
| `cytang/short-pivot-placement` | Calibration 169194000–169194019. Separate evaluation 169194100–169194111. | Can repeated terminal-game labels improve the second settlement on openings that already use recipe-first? Compare raw, fixed recipe and learned second picks. |
| `cytang/short-pivot-strategy` | Calibration 169195000–169195027. Separate evaluation 169195100–169195111. | Do exact disagreements justify a temporary switch? Play both alternatives through the complete next own turn and then return both to the same guarded parent. Fit on visible position features and evaluate the frozen recurring policy. |
| `cytang/short-pivot-robber` | 169196000–169196011 | Does public threat and resource information improve victim choice with the incumbent tile fixed? Use all four seats on both opponent lineups and replay changed decisions for mechanism checks. |
| `cytang/catan-short-pivot-wave` | 169197000–169197011 | Cross the second-settlement learner and the short pivot. Use recipe-first in the factorial, guarded raw and fixed Knight/city as controls, and raw/raw setup as an additional reference. |

## Combined comparison

Play 12 fresh boards, both opponent lineups on each board, and all
four focal seats. Six arms give 576 resolved games. Run the three fixed
controls before loading either model. The four factorial arms always
use recipe-first, with raw or learned second placement and guarded raw
with or without a short pivot. The fixed Knight/city arm uses recipe-first
and the raw second settlement. All setup road choices come from the
current planner.

The standalone panels measure the two policies before combination.
Freeze model parameters and both model files before opening the
factorial results. Run the combined panel as a diagnostic even if
an independent lane fails to show a gain. Keep the robber intervention
separate. Compare all paired outcomes on the original 12 board clusters,
including both lineups within each cluster. If neither a second placement
nor a pivot changes, require exact action-trace and endpoint identity.
The interaction equals both changes minus each change alone plus the
common recipe-first and guarded-raw reference.

## Audit

- [ ] Verify all board and seed roles, model bindings, and original legal
  actions. Recheck every shared roll prefix, including games that outlast
  the reference trajectory.
- [ ] Replay specific changed games, including a gain and loss where the
  sample supports both. State which decisions changed and how the new
  trajectories ended.
- [ ] Archive exact games, samples, models, and reports. Run focused
  tests and the final suite at a fixed commit.

## Temporary pivot from fixed Knight/city starts

Calibration proposed switches solely from Knight/city to raw. Before
examining the standalone outcomes, extend the pivot lane on its
predeclared 12-board holdout. Compare fixed Knight/city with the
same frozen two-turn policy initialized to Knight/city. Keep its raw
setup and matched chance schedule. The combined factorial continues
to test pivots from guarded raw with recipe-first setup.
