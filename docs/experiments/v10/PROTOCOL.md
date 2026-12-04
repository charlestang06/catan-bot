# Combined V10 pilot

## Decisions frozen before confirmation

Publish the combined player with an explicit selector and describe the measured evidence. A claim that V10 improves playing strength requires all games to resolve, an equally weighted paired win-rate gain of at least five percentage points, a positive lower 95% board-bootstrap bound, a two-sided board-level sign-flip p below 0.05, and median per-game p95 latency within twice V9 for both ordinary decisions and quote evaluations. A build that misses the gate is published as a research prerelease. Predictive accuracy and favorable individual replays are insufficient for promotion.

The reference is the annotated tag `v9-reference-2026-12-04`, commit `4ea6e5e5`, selector `v9-discard-value`. All three interventions use that stock agent. The V10 selector applies the market-aware second settlement, the four-seat endgame forecast, and contingent outgoing and incoming trades. Keep certified wins and the production three-offer rules. New selectors leave the tagged reference implementations and weights in place. Recheck one matched reference board against the unmodified tagged tree.

## Design and budget

The development manifest uses three fresh mixed-field layouts and all four seats for eight arms. Isolate the effect of rival finishes by comparing race with solo. Compare contingent trading against direct and cheap-first pricing on the same V9 base. Compare the market opening against the incumbent and an otherwise identical own-economy opening. Component screens are exploratory.

Confirmation tests the prespecified full combination once on four fresh layouts in each of the strong, mixed and human-style fields. The three fields have distinct layouts and equal weight. Each arm plays all four seats, paired by board and seat with matching production chance schedules. The cap is 4,000 steps. No candidate is selected on confirmation. Four physical boards per field are enough for a cheap screen and give imprecise uncertainty estimates.

Use one frozen JSON manifest per panel in `manifests/` and one shared results cache with `python -m colonist_rl.v9_research`. The runner records engine, source, assets and runtime checksums before launching games. Use hash seed 917406 and one BLAS, OpenMP and Torch thread per worker. No checkpoint training or external compute is required.

## Measurements

Record wins gained and lost, unresolved games, final VP, action changes, price paid per acquired card, the fraction of deal turns followed by a paid purchase on that turn, first-city time among games building one, and separate decision and quote wall times. The purchase count alone cannot establish that the particular trade caused the build. The primary comparison uses the physical layout as the sampling unit. Enumerate the within-field board bootstrap for descriptive 95% bounds and boardwise sign reversals for the exact paired randomization diagnostic. Also report each field independently. An all-zero bootstrap for a small sample does not establish equal strength.
