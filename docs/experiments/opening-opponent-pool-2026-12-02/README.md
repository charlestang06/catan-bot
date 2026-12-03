# Opening opponent pool

This is an opt-in evaluation pool. Use `tools.opening_opponent_study.match`
with `specialists`, `hybrid`, or the existing `mixed` table. The returned
clockwise role order starts immediately after the focal seat.

## Protocol

Freeze the board sets, chance domain, lineups and diversity cutoffs in
[protocol.json](protocol.json). The smoke runs one excluded board in all
four seats. The audit uses eight disjoint boards and all four seats. It
walks the actual draft independently under each lineup, then queries all
six policies on every identical opponent settlement or road menu in those
three histories. Shadow policies start fresh on each menu. The heuristic's
tie jitter uses a deterministic board-and-actor seed. Live draft histories
retain their normal state. Record legal target IDs, selected IDs, port
vertices, and the played draft. Report all menus plus the non-forced subset
used for qualification. The three history-conditioned counts make pooling
across related menus explicit.

The full-game panel crosses all three lineups with four focal seats on eight
additional boards. The focal actor is the same raw public planner across
lineups and through both setup and continuation. Specialist assignments
rotate clockwise with board and seat. The original mixed lineup retains
its existing assignment formula and policies. A separate strength panel
places each specialist in the focal seat against the frozen mixed lineup,
paired with the same raw-planner control games. These substitutions
measure the whole policy, including its opening.

The ore–wheat–sheep and wood–brick policies weight combined production
across both placements, with diminishing returns beyond five pips per
resource. The port policy adds the value of improved maritime rates using
the pair's production, so a port can lose to a sufficiently productive
inland site. Setup roads score distance-legal sites one additional road
away using the same preferences. The three continuations reuse the
knight/city portfolio, expansion portfolio and raw planner, respectively.

Each full-game assignment matches the board, focal seat and keyed chance
tape across lineups and strength arms. Rolls are keyed by public turn.
Robber thefts use separate turn-and-index streams and development cards
share the same initial shuffled deck. A different game path can change who
receives a draw or which cards are eligible for a theft. The runner checks
the shared roll prefix. Win intervals resample entire boards, retaining
all four focal seats per draw. Domestic offers are disabled in all arms.
Maritime actions remain available through the normal action menus.

## Reproduce

From a clean checkout of the protocol's base commit with the two study
modules and protocol copied in, run under the repository's locked
environment. If the working checkout has unrelated experiments in flight,
use a clean archive of that commit and set `PYTHONPATH=src` there.

```sh
protocol=docs/experiments/opening-opponent-pool-2026-12-02/protocol.json
for phase in smoke audit panel; do
  PYTHONPATH=src python -m tools.opening_opponent_study \
    --protocol "$protocol" --phase "$phase" \
    --out "runs/opening-opponent-pool/$phase" --workers 6 || break
done
```

Re-run the same command to resume sealed cases. The source and protocol
fingerprint ties every case to its inputs. Summaries are regenerated from
the sealed cases. `source.json` records the hashed inputs.

[Results](RESULT.md) include the full-game and audit readouts. The
`*-cases.jsonl.gz` archives contain one JSON record per assignment and can
be read with `gzip -dc`. The audit stores menu targets and policy choices.
Full-game cases store setup traces, winners, chance seeds, roll tapes and
post-setup action trace hashes.

## Run a new paired opening experiment

The resumable runner defaults to the hybrid lineup. Pass `--table mixed`
for the original reference or `--table specialists` for more draft variety.
Use a fresh output directory when changing tables.

```sh
PYTHONPATH=src python -m tools.fast_paired_study \
  --role smoke --board-start 198745999 --arms raw recipe \
  --out runs/opening-opponent-pool/hybrid-pair-smoke
```
