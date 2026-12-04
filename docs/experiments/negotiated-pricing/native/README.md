# Negotiated pricing in JSettlers Practice

On turn 51, seat 0 offered seat 1 one brick for one wood. Seat 1 refused. Seat 0 then offered two brick for the same wood, and seat 1 accepted. Both offers and the completed exchange appear in the public server replay. [Public replay](public-replay.jsonl.gz)

Four `public-planner-v9+purchase-market-v2` workers played the full game with zero fallbacks. Seat 3 reached 10 points on turn 66. The final scores in seat order were 9, 9, 6 and 10. Of 126 offers, 63 went to one opponent, 45 to two and 18 to all three. The server confirmed 29 trades, with two completed deals on four turns. The paired simulator study measures win rate separately. [Native receipt](receipt.json) · [Server and worker log](server.log.gz) · [Study protocol](../PROTOCOL.md)

To run another four-player game from the repository root, use a fresh output directory, a JDK and the official JSettlers 2.6.10 full JAR. Add `--jar PATH` if the JAR is outside `runs/jsettlers`.

```sh
.venv/bin/python docs/experiments/dynamic-market-arena/native/run.py \
  runs/negotiated-practice --negotiated-pricing
```

JSettlers generates a new board and dice sequence each run. The recorded game used the original JSettlers scheduler, which selected four V2 workers for this game. The command now registers only the four selected Practice workers. The audit checks each worker’s identity, the three-offer limit, the recipients and price of every completed trade, and the server’s final scores. It writes the receipt, compressed public replay and worker log to the output directory.
