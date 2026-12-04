# Lanzenbrecher and colonist-rl

## Seat Lanzenbrecher in our simulator

With the .NET 10 SDK installed, run the installer from the repository root.
It pins the upstream source, verifies the `aru1cjq2` checkpoint, and builds the
Open Seat worker and Arena into `runs/lanzenbrecher/`. The simulator starts
the worker from that directory. Set `COLONIST_LANZENBRECHER_HOME` to its
absolute path when calling from an installed wheel or sharing the installation
with another checkout. Set `DOTNET` to the SDK executable if it is outside `PATH`.

```sh
./integrations/lanzenbrecher/install.sh
.venv/bin/colonist-rl simulate --candidate v10 \
  --opponent-lineup lanzenbrecher v10 v10 --games 1
```

Use `--baseline lanzenbrecher` to fill all three opposing seats. The default
budget is 64 search iterations per decision. `COLONIST_LANZENBRECHER_ITERATIONS`
sets the budget, for example `16` for a quicker CPU game. The shared
`v9_research` runner accepts `lanzenbrecher` in `opponent_lineup` and binds the
local agent, checkpoint and settings into the cache identity.

The worker runs upstream `--fair --serial` on the CPU. The upstream protocol
requests the full referee state to maintain its replica, and its fair search
draws hidden cards from its beliefs. Our engine supplies the legal menu and
handles the three-offer market and card transfers. Lanzenbrecher proposes,
answers and selects partners. Counteroffers are unavailable in this market.
The bridge presents live invitations to their recipients and mirrors settled
card transfers to the other workers. Game rows report the worker's search,
replica repairs, fallback counts, decisions and trades.

## Seat released V10 in Lanzenbrecher

`open_seat_v10.py` connects the released `v10-ladder` policy to Lanzenbrecher's
[Open Seat Protocol v2](https://github.com/OfficialLahusa/Lanzenbrecher/blob/aabaa1912bd971265109e3eab15f9a340878142a/Bridges/PROTOCOL.md).
Use Python from a virtual environment containing the `v10.0.0` release of
`colonist-rl` (release commit `b7ba843e822a42874f4cac659d0cd567f10f5d39`).
The adapter uses that release's policy and model weights, including its V9 move
and incoming-reply policy, V10 quote ladder, partner preferences, and
three-offer turn ledger. It requests the acting seat's view and the event
stream. It uses the referee's legal actions and never substitutes a fallback.

## Seat V10 in the client

Add an entry to `OpenSeatAgents` in Lanzenbrecher's `settings.json`. Use the
absolute paths to the release Python and the adapter. In the client, start a
classic four-player game and pick **Colonist RL V10** for a seat from the start.

```json
{
  "OpenSeatAgents": [
    {
      "Name": "Colonist RL V10",
      "Command": "\"/path/to/v10/.venv/bin/python\" \"/path/to/colonist-rl/integrations/lanzenbrecher/open_seat_v10.py\""
    }
  ]
}
```

The adapter supports a four-player standard game beginning at the first
settlement, with Lanzenbrecher's rulebook negotiation or domestic trades
disabled. When the referee allows counteroffers, V10 can still take a plain
acceptance of its terms. Its published policy has no way to make or evaluate a
counteroffer, so it cancels when the only replies are counters. The other
agents can negotiate through the referee as usual. Lanzenbrecher's finite
bank, development-card and robber rules, and victory timing govern play.

## Run a table test

Build upstream `Arena/Arena.csproj` and obtain the published `aru1cjq2`
checkpoint. The `=is` suffix selects Lanzenbrecher's hidden-information search.
The native Arena rotates the challenger through all four seats on each board.

```sh
export PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
dotnet "$ARENA_DLL" table \
  --challenger "V10=command:\"$V10_PYTHON\" \"$V10_ADAPTER\"" \
  --baseline "Lanzenbrecher=$LANZEN_MODEL=is" \
  --iterations 64 --parallel 4 --max-games 4 --seed-base 932418100 --provider cpu
```

Set `COLONIST_OSP_RECEIPTS` to a fresh directory to record game results and
adapter decision latencies. Run the focused tests with the release Python.

```sh
"$V10_PYTHON" integrations/lanzenbrecher/test_open_seat_v10.py -v
```
