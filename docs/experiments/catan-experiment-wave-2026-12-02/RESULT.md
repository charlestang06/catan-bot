# Catan first experiment wave

Four independent worktrees tested same-turn proofs, a strategy controller,
paired action effects, and incoming trade valuation. A fresh comparison
then tested the fixed finish portfolio with and without the turn solver.
The current planner led that comparison by one win over the combined
candidate. The turn solver showed the clearest repeatable tactical benefit.

| Experiment | Result | Takeaway |
| --- | --- | --- |
| [Prove and finish a winning turn](TURN-PROOF.md) | Repaired the two prior examples. On 12 fresh boards all 36 multi-action proofs were legal and won when replayed. Search plus follow-through converted 9/9 changed turns versus 7/9 for the race parent. Every arm finished 17/48. | Separate discovery from execution. Test the stronger tactical layer inside a strategy that reaches different positions. |
| [Choose a strategy from the board](../first-wave-2026-12-02/STRATEGY.md) | Raw 11/48, production 12/48, expansion 15/48, finish 16/48 in exploration. Leaving out one board at a time, the best opening feature gained two wins versus the fold-selected fixed portfolio and needed four. | Keep the training split unopened. Compare the fixed finish strategy independently. |
| [Learn paired action effects](../catan-first-wave-2026-12-02/ACTION-EFFECTS.md) | 91 roots and 752 continuations. On eight held-out boards, the contextual fit ranked 11/18 non-tied action pairs correctly versus 13/18 for average outcomes by action kind. Regret was .0854 versus .0521. | The present model added little context beyond the action kind. Only one rival-point effect differed and no rival-win effect differed on holdout. |
| [Price both sides of an incoming offer](INCOMING-TRADES.md) | Accepting one flagged offer let the proposer win immediately in both audit streams. In fresh gameplay, raw, score veto, and build-aware veto each won 14/48. | The veto had one useful tactical example. The fixed offer generator exposed too few such decisions to move wins. |

## Fresh combined comparison

The follow-up used 12 other boards and four focal seats per arm. The same
three persistent heuristic opponents played in each match, with corrected
topology, standard rules, and domestic offers disabled. All 192 games
resolved. The combined policy uses per-game state to carry verified routes
and revalidates every step against the current player view.

| Focal policy | Wins / 48 | Mean final VP | Mean game p95 decision time |
| --- | ---: | ---: | ---: |
| Current planner | 16 | 7.48 | 5.80 ms |
| Trading heuristic | 8 | 7.02 | 0.19 ms |
| Fixed finish | 13 | 7.56 | 0.75 ms |
| Finish plus turn proof | 15 | 7.65 | 2.71 ms |

The fixed finish advantage in exploration reversed versus raw. Adding the
prover gained two wins over finish, a difference of 4.17 percentage points
with a whole-board bootstrap interval from 0 to +10.42 points. The combined
candidate was one win behind raw, with an interval from −22.92 to +18.75
points. Proof reason counts measure activations, which can include the
action that finish already intended.

Exact replay reproduced both changes from a finish loss to a solver win.
In both cases the focal player had nine known VP and finish chose to buy
a development card. On board 169050005, the solver exchanged four ore
for wood and built the winning settlement. On board 169050006, it
exchanged two wood for ore twice and built the winning city. Both
terminal outcomes and full first-divergence turns are recorded in
`runs/first-wave/finalists/win-flip-replay.json`.

## Verification and reproduction

The [study plan](../../superpowers/plans/2026-12-02-catan-experiment-wave.md)
records the worktree names and board roles. The local `runs/first-wave/`
directory preserves source bindings, the board journals, branch packets,
and the `STUDY-MANIFEST.json` digests. The four lane reports document their
entry points and limits.

Run the combined comparison with the locked environment and
`PYTHONPATH=src python -m tools.catan_wave_finalist_study --out NEW_DIR`.
The integrated test suite passed 1,901 tests and 48 subtests, with two
skips. Five existing replay tests require an earlier simulator source
hash and still fail. Ruff passed on the new Python files.
