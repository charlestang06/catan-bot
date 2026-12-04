# V10 desktop verification

Four JSettlers2 2.6.10 Practice workers played a headless game with the marginal-forecast pilot, named `v10` in the frozen source and `v10-hand-forecast` in the current release. Each reported the model ending in `v10-contingent-market+forecast-hands`. All four workers finished without falling back. Native seat 2 reached ten points on turn 77. [Receipt](receipt.json) · [Public replay](public-replay.jsonl.gz) · [Server log](server.log.gz)

All 89 public offers matched a worker forecast by turn, proposer and invitees. The game had 48 multi-recipient offers and 34 settled trades. Fifteen offers across all four seats had multiple possible hand states and a supply probability strictly between zero and one. The trace reports the joint probability that any invitee can supply the basket. The V10 scorer prices each invitee using its own marginal hand probabilities. The maximum cumulative tracker resynchronizations observed at a quote were 6, 6, 7 and 6 in canonical seat order. A resynchronization rebuilds that worker's estimate from public bounds and its own hand. [Quote traces](quote-traces.jsonl.gz) · [V10 comparison](../README.md)

To repeat the historical check on a fresh native board, run the following from the repository root at commit `daf54cb` with the project Python environment, a JDK and the official JSettlers2 2.6.10 full JAR. Choose an unused output directory. The verifier checks the JAR digest, freezes the worker and Java sources before play, checks them again at shutdown, and audits the public journal against the workers' traces. The server draws fresh dice for each game. [Source manifest](native-source-manifest.json) · [Verifier](check.py)

```sh
.venv/bin/python docs/experiments/v10-forecast-only/native/check.py \
    runs/v10-forecast-only-native --jar runs/jsettlers/jsettlers-2.6.10-full.jar
```
