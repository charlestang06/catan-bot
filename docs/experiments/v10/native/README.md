# Four V10 players in desktop Practice

JSettlers2 2.6.10 completed one headless classic game with the combined V10 Python worker verified in all four seats. Native seat 3 reached ten on turn 56. Final scores in seat order were 6, 5, 8 and 10. The referee recorded 86 offers, including 53 sent to multiple seats, and 24 completed player trades. The largest number of offers in one turn was three. All workers finished with zero fallbacks. [Receipt](receipt.json) · [Public referee journal](public-replay.jsonl.gz)

The first integration check found that the Java bridge omitted V10's trade receipts, causing workers to fall back on startup. The published receipt is from a fresh game after the bridge fix. This check measures native compatibility. Win-rate comparisons use the separate production evaluator.

To reproduce the original V10 integration, run the following from a checkout of release commit `9be85a09` with the project Python environment and a JDK. The verifier checks the official full JAR's SHA-256, compiles the Practice adapter, starts the native referee with the V10 selector, and verifies the public winner and four worker identities. JSettlers chooses a new game and dice for each run. Supply a fresh output directory and use `--jar` when your installed JAR resides elsewhere. [Qualified V10 ladder desktop receipt](../../v10-strength/ladder/native/receipt.json) · [Marginal-forecast pilot desktop verification](../../v10-forecast-only/native/)

```sh
.venv/bin/python docs/experiments/v10/native/check.py runs/v10-native-check
```
