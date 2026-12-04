# Frozen V9 reference audit

Release candidate `51e690b954b9cc6f4c2a6763999ad4252caad70f` and the annotated reference `v9-reference-2026-12-04` instantiate the same explicit V9 focal policy and opponents in every benchmark seat. The annotation resolves to commit `4ea6e5e5caf9c2b89f0d855589e8ce4fb1f644bb`. The verifier reconstructed the annotation’s package digest from its Git tree and matched its Python, NumPy, Torch, hash seed and corrected Catanatron engine identity. The release tree has a distinct package digest, so the production runner gives it separate cache entries. [Exact identities and hashes](reference-audit.json)

The six published model assets cover contested sites, human opening and spending, V9 economic weights, its neural economic correction, and the settlement opening checkpoint. Their SHA-256 hashes matched the annotation independently on both Git trees. The dependency lock also matched. The verifier imported each committed package in its own process and exercised the production driver’s constructors for all four focal seats in all three fields. The focal selector resolved to `v9-neural-economic-value+robber-forecast+discard-value+purchase-market-v1` on both trees. The mixed field used V9’s preceding discard heuristic, the heuristic player and GreedyNoTrade in the specified clockwise order. The human-style field used HumanTournamentPolicy immediately clockwise from the focal seat and two pinned V9 players. The strong field used three pinned V9 players. The initialization check exercises roster construction without playing games. [Audit implementation](reference_audit.py)

Source review found that the shared simulator evaluator changes record quote durations, completed purchases after a deal and optional policy counters. Its driver preserves the call to the same proposer, action execution and chance streams. The runner interleaves policy blocks when scheduling work. The release adds V10 selector branches and changes the simulator CLI and desktop defaults. Explicit benchmark selectors retain their original branches. The ordinary V9 decision modules, market policy, engine, opponent driver, human proxy, heuristic and greedy implementations are byte-identical in the two trees.

## Board-level uncertainty

The independent computation read the original game receipts for five archived development stages, covering 40 arm summaries including their references. With four focal seats on every board and the same number of boards in each field, the average of the field win-rate differences equals 25 times the average signed per-board win-count difference. Independently reconstructed point differences and exact two-sided sign-flip probabilities matched all summaries. The sign-flip check grouped boards by absolute difference and counted sign outcomes with binomial coefficients.

The bootstrap check enumerated the within-field distribution of drawing the observed boards with replacement and combined the three field distributions. Compared with those exact discrete percentile bounds, the 40,000-draw summaries matched to within one focal outcome in each stage. The largest endpoint shifts were 2.78 percentage points across 36 assignments in the first screen and 1.67 points across 60 assignments in the third screen. The ten-board-per-field validation had identical endpoints. These checks assess arithmetic under the prespecified design. Intervals from three or five boards per field can be unstable. The sign-flip test assumes exchangeability of policy labels within paired boards under its null. The exploratory p-values are unadjusted for selection among multiple challengers.

Reproduce with the project’s pinned environment from a checkout containing the candidate commit and annotated tag.

```sh
.venv/bin/python docs/experiments/v10-strength/reference_audit.py
```

The default audit covers the committed reference and release trees and the stage archives present under `artifacts/`. Pass `--repo` for another checkout or `--artifacts` for a different set of checksummed stage bundles.
