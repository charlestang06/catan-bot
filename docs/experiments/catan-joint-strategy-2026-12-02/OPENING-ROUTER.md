# Learning a first settlement and a strategy from completed openings

The setup router won **30 of 120** board-out-of-fold outcomes. Adding
the learned first settlement also won **30 of 120**. Raw placement with
guarded raw was the best fixed pair in every training fold and won
**33 of 120**. These are calibration estimates. The frozen bundle is
available for the separate factorial comparison.

## Calibration design

Calibration uses boards `169190000`–`169190019`, with two rotating
focal seats on every board. Even boards use three persistent heuristics.
Odd boards use a persistent heuristic, the fixed finish portfolio and
the fixed expansion portfolio. Each of the four seats is focal five
times against each lineup. All games use the corrected standard 10-VP
simulator and legal maritime trades, with domestic offers disabled.

At the focal player's first settlement, the raw planner selects the
incumbent and the fixed recipe rule nominates one action from the same
legal menu. Each branch uses the raw planner for the focal player's
second settlement and both initial roads. Their legal menus can change
with the first placement. Equal first actions share one completed
opening and one set of replays. Both guarded continuations play each
distinct completed opening on three independent chance seeds. Copies
of that opening share the entire public checkpoint. Within each
chance seed, branches share dice by turn, a development deck shuffle,
and robber theft randomness by turn and occurrence.

## Fit and cross-fit

Each guarded match contributes `won + 0.005 × final VP`. A win difference
on any one of the three streams exceeds the largest possible difference
from final VP. Both models use standardized ridge with penalty 1 on the
weighted average squared loss and an unpenalized intercept. A positive
prediction selects the alternative.

The setup router predicts Knight/city utility minus raw utility on the
same completed opening. Its ten features measure public production,
recipe bottlenecks, shared development-resource rolls, port coverage,
settlement and road access, and the strongest opponent recipe prospects.
Each board/seat case has equal fit weight, split across distinct
openings where the first actions differed.

The first-pick model learns on disagreements between raw and recipe.
It uses differences in the fixed recipe score, eight-roll access to
development, city and settlement recipes, productive ports, and
complementary site access. Its target is the recipe opening's utility
minus the raw opening's utility under a router trained on other boards.
Each opening's strategy is chosen from its features before scoring its
replays. The first-pick policy is applied at the first legal settlement
menu. After setup, the frozen setup router chooses the strategy.

For every outer board fold, both fits use labels from the remaining
boards. The first-pick training targets are generated with
inner leave-one-board-out routers fit within those same boards. The
fixed policy is selected in each outer fold from the four combinations
of raw or recipe placement and guarded raw or guarded Knight/city.
Cross-fit performance estimates use the exact recorded continuation on
each held-out board. The final frozen coefficients use all calibration
boards with board-out-of-fold placement targets.

## Calibration readout

Raw and recipe proposed different first settlements on 22 of 40 cases.
The other 18 cases reused both strategies' three replays. The matched
table contains 480 outcome labels from **372 actual completed games**.
The winner counts below use three chance streams for each of the 40
board/seat cases.

| First settlement | Continuation | Heuristics wins / 60 | Mixed wins / 60 | Total wins / 120 | Mean final VP |
| --- | --- | ---: | ---: | ---: | ---: |
| Raw | Guarded raw | 21 | 12 | 33 | 6.94 |
| Raw | Guarded Knight/city | 14 | 11 | 25 | 6.42 |
| Recipe | Guarded raw | 18 | 8 | 26 | 6.95 |
| Recipe | Guarded Knight/city | 14 | 11 | 25 | 6.56 |
| Raw | Learned router | 20 | 10 | 30 | 6.74 |
| Recipe | Learned router | 18 | 10 | 28 | 6.88 |
| Learned first pick | Learned router | 19 | 11 | 30 | 6.76 |

Relative to the best fixed pair selected in each fold, the joint
model was three wins behind (−2.50 percentage points, 95% board
bootstrap −6.67 to +1.67). The routing-only model was also three
wins behind (−5.83 to +0.83 points). Adding the first-pick model to
routing changed eight of the 22 eligible first settlements and kept
the same strategy in all eight. One change gained a win and one lost
a win, for a difference of zero (95% board bootstrap −2.50 to +2.50
points). The setup router chose Knight/city on nine of 40 raw
openings. Under fixed recipe placement it changed the continuation
in one case relative to routing from the raw opening at that same
first menu.

The win-count preference between the two strategies strictly reversed
with the first settlement in four of the 22 divergent cases across the
three sampled streams. On mixed board `169190005`, seat 1, the held-out
joint fit chose recipe vertex 15 over raw vertex 18 and routed both
completed openings to Knight/city. Recipe won one of the three games
and raw won zero with Knight/city. On heuristic board `169190014`,
seat 3, the held-out fit chose recipe vertex 22 over raw vertex 0.
With guarded raw on both completed openings, recipe won one game
and raw won two.

## Verification

All paired branches shared a first legal menu and the required setup
incumbents. Every copied opening matched its public checkpoint. The
archive checked 45,481 roll slots, including reused labels, against
their shared streams. Replaying both divergent openings on board
`169190000`, seat 1, reproduced the 12-game journal byte for byte.
An independent weighted least-squares refit reproduced both frozen
coefficient sets within `1e-12`. Thirty focused tests passed, including
a held-board mutation test for the nested fit and an exact-action test
for the first-pick policy.

## Reproduce

```sh
PYTHONPATH=src python -m tools.joint_opening_router_study \
  --workers 2 --out runs/joint-strategy/opening
```

The run archive contains a source-bound intent, exact setup actions,
public checkpoint fingerprints, per-stream terminal results and dice,
the frozen bundle, and per-board held-out strategy and placement choices.

Load [the frozen bundle](opening-router-frozen.json) with
`JointOpeningBundle.load(path)`. Call `choose_first(view, incumbent)`
at the first settlement and `choose_setup(view)` on the completed
public opening.
