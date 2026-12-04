# What can the player still build after a seven?

The Division 1 championship archive contains 415 player-discard events across 102 of 105 games. Of these, 163 came in the middle third of observed rolls and 200 in the final third. The record identifies the discarding player and omits the discarded cards. [Championship archive](../../tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz) · [Counts and simulated cases](result.json)

Thirteen of 32 matched simulator boards reached a first focal discard at four or more known points. The audit enumerated 212 distinct retained hands across those decisions. The snapshot precedes the subsequent robber move or another dice roll. [Protocol](PROTOCOL.md) · [All 32 boards](result.json)

On mixed board `999342031`, seat 3 rolled a seven on its own turn at six points. It had two wood, four sheep and two wheat. Stock kept two wood, one sheep and one wheat. Of nine possible retained hands, only one kept a scoring build. One wood and three sheep could pay for a road through the 3:1 port by trading the sheep for brick. Four legal edges would claim Longest Road.

On the archived chance tape, forcing that retained hand changed the robber tile, and the unchanged planner bought a development card and ended its turn. It never acquired Longest Road and finished with seven points. An experiment testing discard planning could pair the retained hand with a recheck of the planned scoring action immediately after the steal. [Two full-game outcomes and same-turn actions](fork.json)

All 32 stock action and offer traces, dice, shuffled decks, winners and final scores reproduced. Run these commands from the repository root to regenerate the diagnostics.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/v8-mid-late-priorities/discard/audit.py --workers 3
.venv/bin/python docs/experiments/v8-mid-late-priorities/discard/audit.py --check
.venv/bin/python docs/experiments/v8-mid-late-priorities/discard/fork.py
```
