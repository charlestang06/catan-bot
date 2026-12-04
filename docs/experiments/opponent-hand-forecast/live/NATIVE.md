# Native Practice verification

The two receipts record the same [source manifest](native-source-manifest.json). Its digest covers package Python, JSON/NPZ/PT assets, the Java adapter and the referee launcher. The historical training driver `scaling_study.py` runs independently of the native worker and is excluded.

Both selectors use the released JSettlers2 2.6.10 headless Practice referee. The verifier checks the official JAR hash, compiles the Java adapter, and starts one four-robot game with a separate forecast worker for each seat. Each run uses a newly drawn board and dice.

To reproduce these historical receipts, run the verifier from a checkout of commit `98dea44c` with the project virtual environment and a JDK. Supply an official JAR and a fresh output directory. Substitute `v10-hand-forecast` to verify that selector.

```sh
.venv/bin/python docs/experiments/opponent-hand-forecast/live/native_check.py \
    runs/native-v9-hand-forecast --selector v9-hand-forecast \
    --jar runs/jsettlers/jsettlers-2.6.10-full.jar
```

A passing receipt requires a public winner with at least ten points, four workers reporting the exact selected model identity, and zero worker fallbacks. It also requires that every public offer matches a worker trace by turn, proposer and invitees. The verifier converts seat numbers using the game's first settlement. At least one public offer must have used multiple weighted hand states and produced a probability strictly between zero and one that an invitee could supply its basket. When several offers share the same turn and audience, the check reports a conservative minimum count. Each receipt records the largest number of tracker resynchronizations observed at a submitted quote for each seat. Resynchronization rebuilds the estimate from that seat’s public bounds and own hand and can discard accumulated evidence.

[Four V9 workers](native-v9/receipt.json) · [V9 journal](native-v9/public-replay.jsonl.gz) · [V9 quote traces](native-v9/quote-traces.jsonl.gz)

[Four V10 workers](native-v10/receipt.json) · [V10 journal](native-v10/public-replay.jsonl.gz) · [V10 quote traces](native-v10/quote-traces.jsonl.gz)
