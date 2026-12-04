# Sequential price ladder verification

The release package at `74e17516983067c91104d77507a91b71b777578a` passed the 48 focused market, preset, native-packet and Java receipt checks. Its simulated decisions and complete native game have separate receipts. [Implementation and gameplay checks](README.md)

Using the project environment and the official JSettlers JAR, the full non-gameplay pytest run recorded 2,574 passes, seven failures, four skips and 53 deselected gameplay tests. It also recorded 48 passing subtests. The same seven failures were reproduced against the pre-release main commit `9be85a093a3d54fd55914b9da106cbb7128ad5e1`.

| Tests | Result on both revisions |
| --- | --- |
| One native-opponent metadata test | Its audited value-function source hash comes from an earlier Catanatron revision. The installed source matches the pinned benchmark engine. |
| Five public-fact replay tests | The historical fixtures and identity assertions require an earlier engine revision. |
| One second-settlement replay | The deterministic continuation had the expected winner after 335 steps. The fixture expects 268 steps. |

The optional browser and accelerator tests accounted for the four skips. The production harness used the same Catanatron build, benchmark assets and opponent routing for both policy arms. [Frozen benchmark audit](../REFERENCE-AUDIT.md)

## Verification after integrating the hand forecasts

The integrated package passed 111 tests covering V10 pricing, presets, the release gate, the shared runner, hand forecasts and JSettlers. Its replay and native game receipts are available separately. [Integrated package checks](../integration/README.md)

The full non-gameplay run on the integrated checkout recorded 2,612 passes, 16 failures, one setup error, four skips and 53 deselections. The seven earlier engine/fixture failures are listed above. Nine student-label tests constructed their expected historical records by exporting the current dataclass, which now includes an optional hand forecast. The production writer already omitted this field when absent. After correcting the expected historical record, all 59 student-label tests passed. The setup error occurred because the checkout changed during provenance collection. That same case passed in an isolated rerun. Across these runs, the seven documented historical failures remain.

## Stable package after choosing the price ladder

The final package passed 147 tests for the four research arms, both pricing paths, forecast-observer routing, native packets, default game commands, the production runner and the qualification verifier. The seat-rotation test gives the observer 24 game steps so even the last rotating seat receives a view. Separate checks regenerated the four-arm study’s report, summary and original receipt archive byte-for-byte using its frozen source. The earlier pilot study also reproduced its original two panels. [Final receipts and native game](../integration-final/README.md) · [Reproducing the four-arm comparison](../../v10-pr34-compare/README.md)
