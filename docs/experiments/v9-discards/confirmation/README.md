# V9 value discard confirmation

The development panel selected whole-hand value for its latency and paired outcomes. This panel compares the selected default, `v9`, with the previous production policy, now named `v9-discard-heuristic`. The opponent lineup uses that explicit previous policy so the matchup stays the same as in development.

The [frozen study](study.json) assigns both policies all four seats on each of 24 fresh boards. All 192 games use the production multi-offer market and a 4,000-step limit. The harness freezes the source digest, model weights and runtime before the first game. Python hashing uses seed 917406. There is one final analysis.

The primary outcome is the difference in focal win rates on matched board and seat assignments. We count wins gained and lost and compute an approximate two-sided 95% Student t interval over the 24 within-board differences (23 degrees of freedom). Evidence for a win-rate improvement requires every game to finish and the interval's lower bound to exceed zero. Report unresolved games and action-weighted mean latency for focal decisions and for discard actions. The release sets the requested default even if the win-rate estimate is inconclusive.
