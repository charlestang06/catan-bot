# Catan follow-up experiments

The turn-win solver added two wins in the 32-board confirmation and
preserved every winner in the 16-board lineup comparison. The
action-effect probe found a specific development-card purchase
disagreement worth testing in full games. The richer simulated proposer
created more consequential offers and produced only one harmful
intercept for the frozen veto.

The four worktrees used disjoint new boards and the corrected standard
simulator. The two policy panels and offer diagnostic resolved 608 full
games. The action probe played 28 additional source games and labeled
700 paired continuations.

| Experiment | Result | Decision |
| --- | --- | --- |
| [Current planner plus turn-win solver](INCUMBENT-PROOF.md) | 35/128 wins versus 33/128 for the planner. Two losses became wins, with zero reversals. The solver won 17/17 changed turns versus 11/17 in exact planner replays. All 27 selected multi-action proofs passed engine replay. | Keep the solver as a candidate for guaranteed finishes. The paired win-rate difference was +1.56 points, with a 95% board bootstrap interval of 0 to +3.91 points. |
| [Same policies against mixed opponents](MIXED-TABLE.md) | Both arms won 21/64 against three heuristics and 17/64 against heuristic, finish, and expansion opponents. The solver changed 33 decisions across both lineups. All 72 route activations passed engine replay, and every game kept the same winner. | The solver found legal finishes on both tables. A win-rate gain on the mixed table remains uncertain. |
| [Trade, BUY, and pass disagreements](ACTION-DISAGREEMENTS.md) | Holdout yielded 34 exact disagreements, 11 with all three options. Utility regret was .1990 for raw, .1083 for short search, and .1063 for simple means fitted on separate boards. Changes in actual focal points were uncertain. | Target a narrow purchase decision in a fresh full-game test before fitting a contextual policy. |
| [Richer incoming-offer support](OFFER-SUPPORT.md) | Incoming offers rose from 142 to 500 and distinct terms from 20 to 92. Consequential accepts covered 12/12 boards versus 9/12. One harmful frozen-veto intercept fell short of the three-board pilot gate. | Use the recipe proposer to generate simulated alternatives. Keep the veto parked. |

## Decisions worth replaying

- On board 169110024 in seat 2, the solver picked the road that granted
  Longest Road and won at ten points. The planner chose a different edge
  and lost. On board 169110030 in seat 1, the planner would have passed.
  The solver exchanged four wheat for a brick and claimed Longest Road
  with the resulting road, taking the score from eight to ten.
- Against the mixed table on board 169120001 in seat 3, the planner would
  have bought a development card at nine points. The solver exchanged four
  ore for a wood and built the winning settlement. The planner also
  eventually won this match.
- On board 169140000 in seat 1, the recipe proposer offered one wheat for
  two ore. Accepting enabled the proposer to score in both audited
  continuations and produced no focal gain. The same frozen veto also
  flagged an offer on another board where rejecting could cost the focal
  player a point.

## Next experiments

Compare an immediate-win guard with the full turn solver on fresh matched
boards. The first confirmed gain needed the exact winning road, while the
second needed a trade and a road. The full solver's near-ten post-roll
p95 was 40.57 ms versus 23.80 ms for the planner under concurrent load.
Measure latency in isolation and include the pre-roll Knight cases when
checking how much the smaller guard covers.

In parallel, test a small BUY gate against the frozen planner in full games. Ask
whether the exact bank exchange or pass preserves a publicly reachable
city or settlement soon enough to outweigh the value of a development
card. Use the observed purchase disagreements to define the gate, then
hold out fresh boards across both opponent lineups. Score actual points,
complete-game wins, and the count of BUY overrides. Use urgency and early
game separately when reviewing changed decisions because development
cards can pay off beyond the probe's next-own-turn window.

## Reproduction

The [study plan](../../superpowers/plans/2026-12-02-catan-follow-up-wave.md)
records the board roles. The lane reports give the exact runner
commands, sampling rules, and limits. The local `runs/follow-up-wave/`
archive holds the game journals, exact actions, source bindings, and
`STUDY-MANIFEST.json` file digests.

The integrated suite passed 1,910 tests and 48 subtests, with four skips.
The same five public-fact replay tests failed on the starting revision
and the experiment branch because their fixtures bind an older
`simulator.py` SHA-256. A separate run during the simulations also hit
an intermittent imitation-study failure. Both the isolated retest and
the final full run passed that test. Ruff passed on all eight changed
Python files. Verification rebuilt the four result summaries from the
archived decisions and checked the source bindings and all 87 files.
