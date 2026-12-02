# Learn initial settlement value from complete games

## Design

At each of the current planner's two setup settlement decisions, record
the exact player view. Nominate four distinct legal targets by taking the
planner's choice and then the best remaining targets for site pips,
recipe value, and road or port access. Branch the corrected engine at
that exact menu, force only the nominated settlement, then use the
incumbent for the setup road, all remaining setup, and ordinary play.
Each continuation faces three persistent trading heuristics with domestic
offers disabled. The four candidates start from the same deck and
engine and opponent random states. Divergence can change when later
random events are consumed.

Feature inputs include resource-specific production and board scarcity,
potential complementary settlement sites, port access, nearby expansion,
and the exact second settlement's starting cards. Build thresholds model
joint wood and brick for roads, wood, brick, sheep and wheat for
settlements, sheep, wheat and ore for development cards, and wheat and
ore for cities. The bank-free production samples use 96 shared dice
sequences. One roll can produce multiple resources from both sites, so
build access preserves shared number tokens. The production samples
model how soon the cards might arrive. Full games supply labels that
include competing settlements, actual trades, awards, and wins.

Fit separate ridge weights for the first and second settlement from
24 boards and two rotating focal seats per board. Target the terminal
win indicator plus one-quarter of final known VP divided by ten.
Center outcomes and features within the legal menu, with equal weight
per menu. A board-level cross-fit scores the logged ranks before the
full training fit. Freeze the final coefficients before fresh play.

The fresh test compares three arms on the same 16 boards and all four
focal seats. The current planner, the fixed recipe score, and the
learned ranker differ only in the two setup settlement choices. The
recipe and learned arms share a candidate generator. The learned arm
retains the incumbent unless its best predicted utility exceeds it by
.015. Each arm replans the second settlement on its own realized menu.

## Results

Training completed 384 full-game continuations from 96 legal menus.
Leaving one board out at a time gave the first-settlement
recipe rule 20/48 wins, versus 15/48 for both the incumbent and the
ranker. On the second settlement, the incumbent won 15/48, the recipe
rule 14/48, and the ranker 12/48. The incumbent's two forced-rollout
continuations matched winners, exact focal VP, and step counts at every
paired checkpoint.

| Arm | Wins / 64 | Mean final VP | First / second changes | Setup p95 |
| --- | ---: | ---: | ---: | ---: |
| Current planner | 21 | 6.83 | 0 / 0 | 1.39 ms |
| Fixed recipe score | 23 | 7.61 | 40 / 44 | 42.60 ms |
| Learned ranker | 20 | 7.36 | 24 / 39 | 50.88 ms |

The fixed recipe gained 12 and lost 10 paired games against the
planner. Its +3.13 percentage point estimate had a 95% board bootstrap
interval of −7.81 to +14.06 points. The learned ranker gained 10 and
lost 11, with an interval of −17.19 to +15.63 points. Both alternatives
increased mean final VP. The fixed recipe finished with the best wins
and mean VP of the three arms in this sample. Setup latency was recorded
while other simulations were running.

At the second placement on board 169180106 in seat 0, the ranker selected
vertex 10 over vertex 1 after the same first settlement. It preserved
road funding capacity and added three ore pips to an opening with none.
This run won, and the incumbent finished at four VP. On board 169180100
in seat 1, the ranker instead chose 40 over 3 after the same first
settlement. It traded all ore production for more wheat and sheep and
finished at six VP in a game the incumbent won.

The [first-settlement ablation](FIRST-PLACEMENT-ABLATION.md) uses a
separate board panel. Its stage-specific variants test the training
signal from the first-settlement recipe choices.

## Scope

Each training target comes from one terminal continuation. The
training rankings include both opening quality and chance from that
continuation. The second-stage trainer sees openings from the
incumbent's first settlement. Deployment can reach different second
menus when the first placement changes. Second-stage changes are
counted against the incumbent choice on each actual menu. The learner
ranks four public nominees for the tested continuation, so its scores
depend on candidate coverage and the frozen policies used after setup.

## Reproduction

Use the locked project Python.

```sh
PYTHONPATH=src python -m tools.opening_position_value_study --out NEW_DIR --workers 2
```

The local `runs/opening-strategy-wave/placement/` archive contains
role assignments, board and seat packets with exact choices and full
game outcomes, source hashes, and the model frozen before holdout.

Verification replayed all 240 training and holdout setup prefixes with
the recorded focal choices. It reconstructed 480 menus and their
candidate features, refit the same weights, and recalculated all
holdout summaries. The stored snapshots omit particle beliefs. The
full simulator prefix restores the incumbent's deterministic tie-breaks
when those beliefs change its seed.
