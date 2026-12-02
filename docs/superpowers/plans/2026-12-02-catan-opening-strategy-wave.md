# Catan opening and strategy experiments

Use four independent worktrees from `37fbf900`, the corrected standard
simulator, persistent opponents, and fresh board roles. Keep experiments
at the existing defaults outside their scoped decisions. Log complete
games, exact legal changes, board-paired estimates, and source bindings.

| Worktree | Board roles | Experiment |
| --- | --- | --- |
| `cytang/opening-wave-proof` | 169150000–169150015 | Separate the immediate-win guard from full turn search and follow-through. Include pre-roll Knight wins and inspect latency outside the concurrent panel. |
| `cytang/opening-wave-buy` | 169160000–169160015 and optional separate mixed-table role at 169160100–169160111 | Test a frozen development purchase gate at exact legal disagreements with a publicly reachable city or settlement. |
| `cytang/opening-wave-portfolios` | Calibration starts at 169170000 and holdout at 169170100 | Fit a selector for distinct Longest Road, Knights and cities, and expansion strategies. All arms share actual initial settlement and road choices. |
| `cytang/opening-wave-placement` | Calibration 169180000–169180023; holdout 169180100–169180115 | Learn which initial settlement targets lead to wins from complete simulator games. Test the learned opening policy and a fixed recipe score against the current planner. |

## Placement protocol

On 24 calibration boards, use two rotating focal seats per board.
Take both initial settlement decisions from the current planner's
placement sequence. At each root, retain the incumbent and up to three
distinct public nominees emphasizing production, recipe access, and
expansion or ports. Fork the corrected engine from the exact same menu
and complete the game with the existing policies for each candidate.
The live decision rule only sees the actor's observation.

Represent candidates by five-resource production, correlated dice-token
production over shared short roll samples, joint funding capacity for
the four build and purchase recipes, initial resource grants, ports,
scarcity, and potential complementary placements and road sites.
Train separate regularized linear rankers for the first and second
settlement, centering features and targets within each observed root.
Use wins as the primary target and a smaller final-VP term for
direction among losses. Freeze coefficients and the candidate generator
before a 16-board, all-four-seat test of the planner, the fixed recipe
rule, and the estimator. All later play and setup roads use the current
planner. Report wins, starting features, candidate choices, and latency
with whole-board paired estimates.

## Sensitivity checks

Replay the fresh portfolio board-seat schedule with the raw planner
and the exact same immediate-win guard the specialists use. Freeze
the control before seeing the portfolio holdout. Use it to check how
much of a specialist comparison could come from tactical finishing.

The placement training menus favored the fixed recipe score for the
first settlement and favored the planner for the second. On new boards
169180200–169180211, compare the planner, recipe score on the first
settlement only, and recipe score on both. Freeze using only that
training signal. Use all four focal seats and the same policies for
setup roads and later decisions.
