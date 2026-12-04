# Native JSettlers deployment check

Four independent V9 traders using the original `purchase-market-v1` pricing policy play one classic game on JSettlers 2.6.10. The robot-only scheduler seats four third-party clients. The server and all four Java clients use Practice's in-process string transport. Each client launches its own Python worker over standard input and output. The server checks each trade and records who accepted it.

The recorded game ended on turn 58 with native seat 2 winning 10–7–7–5. All four workers completed the game. Of 105 offers, 47 went to one opponent, 46 went to two and 12 went to all three. The server confirmed 28 trades. Players made multiple offers on 35 turns and completed two trades on four turns. On turn 56, seat 0 traded brick for wheat with seat 1, built a road, traded wood for brick with seat 3 and built a settlement. [Public replay](public-replay.jsonl.gz) · [Native receipt](receipt.json)

Run from the repository root with a JDK, the project virtual environment, and the official 2.6.10 full JAR. The default JAR location is `runs/jsettlers/jsettlers-2.6.10-full.jar`. Use `--jar` to select another copy.

```sh
.venv/bin/python docs/experiments/dynamic-market-arena/native/run.py runs/dynamic-native-check
```

Use a fresh output directory for each run. The launcher authenticates the V9 release and the JAR. It verifies each archived Python and Java source against the published receipt, compiles the bridge and starts a headless native game. JSettlers generates the board and dice, so another run can produce different offers, scores and winners. [Original source bundle](../reference/purchase-market-v1-native-sources.zip)

The archived scheduler starts both third-party and built-in clients and requests four third-party seats. If JSettlers assigns a built-in robot, the identity check rejects the run. Use a new output directory to draw another game.

The audit matches every completed exchange to the most recent public proposal by that turn's owner, checking the price and intended recipients. It checks the three-offer limit, identifies all four workers and reads the winner and scores from the final server broadcast. The receipt includes source fingerprints, audience sizes, completed deals and same-turn purchases. The journal contains the public board and game events. The transcript records the server and worker messages.

[Native game receipt](receipt.json) · [Public replay](public-replay.jsonl.gz) · [Server transcript](server.log.gz)
