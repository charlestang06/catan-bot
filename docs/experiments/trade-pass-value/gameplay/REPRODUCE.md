# Archived v5 gameplay comparison

The three alternatives use identical ordinary policy code, trade replies, legal actions, setup and within-panel randomness. V5 uses its original protected proposal method. Learned adds its human-trained fallback. Gate runs the learned method and may pass only when that method has returned the fallback ranker's actual offer after the public finish checks. A withheld offer consumes the turn's sole proposal window. An independent learned proposer with the same warmed finish state checks every gate decision outside the latency timer. [Runner](games.py) · [Experiment design](../protocol.json)

The frozen board book gives layout digests, all four seats, clockwise rivals and chance seeds for 217 physical layouts. The even boards have three v5 rivals. The odd boards have one v5, one ore–wheat–sheep specialist and one port specialist. Each specialist uses its own ordinary policy, the goal proposer and a heuristic for incoming offers. Chance pairs the shuffled development deck and indexes dice by turn and robber steals by turn and ordinal. Each policy plays its own complete game from setup to a terminal winner. The comparer requires identical opening placements, common-turn dice, and the entire pre-action trace at every shared proposal through the first different offer. All assignments with identical offers must match through termination. [Frozen layouts](boards.json)

## Observation-dependent tie breaks

In native v5 an ordinary fallback's random tie seed includes the complete serialized observation. An otherwise harmless rejection advances its version twice, appends an event and changes the generated identifiers for later trades. Those bookkeeping changes alone can change a later bank trade. For this research comparison, tie jitter depends on the current actor's hand, development cards, legal action contents, economic and board state, beliefs, and meaningful decision context. Its seed ignores event records, observation version and opaque offer identifiers. All substantive decisions still receive the actual observation, including the full available event record. All three arms use the same tie rule. The native-default comparison tests the exact deployed policy's own tie behavior separately. [Tie coupling](coupling.py) · [Native-default study](../default/protocol.json)

The earlier counterexample reconstructs the original warmed trade position before changing the tie seed. With the new coupling, the real recipient still declined. All 241 remaining chosen offers/actions, including 51 dice rolls, then matched the pass trajectory through the same terminal winner. Response action comparisons normalize their generated offer IDs. [Replay](check_coupling.py) · [Receipt](coupling-check.json)

The frozen ordinary policy also carries memory. In two of 300 rejected development futures, the recipient counted answering on another player’s turn toward its early-city saving window. Its later purchase changed even with matching tie seeds. This is an actual difference in the policy’s stored turn count. Both primary arms retain that behavior. [Development replay and sensitivity](../model/README.md#rejected-offers-and-residual-policy-state)

## Commands

Run from the repository root with the corrected engine in the locked project environment. Rebuilding the results needs the committed development coefficients and the archived public v5 runtime.

```sh
study=docs/experiments/trade-pass-value/gameplay
source_dir=runs/second-tournament-replay/policy
mkdir -p "$source_dir"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$source_dir"
export PYTHONPATH="$PWD/$source_dir/src"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$study/panels.py"
.venv/bin/python "$study/check_coupling.py"
.venv/bin/python "$study/seal.py"
for panel in smoke pilot confirmation; do
    .venv/bin/python "$study/games.py" "$panel" --workers 4
    .venv/bin/python "$study/summarize.py" "$panel"
    .venv/bin/python "$study/verify.py" "$panel"
done
.venv/bin/python "$study/decision.py"
.venv/bin/python "$study/latency.py"
```

The runner resumes complete seat/arm checkpoints from `runs/trade-pass-value/gameplay` after checking their source identities. The original run computed control games blind during development. After model freeze it ran the gate smoke, pilot and confirmation panels in order. Every summary includes wins, discordant pairs, subgroup differences, latencies, proposals, acceptances, and the first withheld offer. The 20,000 paired bootstrap draws resample physical boards and retain all four seats. The verifier reads the published cases, reconstructs the paired counts and intervals, recomputes the saved withheld proposals' public features, and repeats prespecified terminal games. On the pilot and confirmation it repeats the three arms on the first board at seat zero and second board at seat one. On the single excluded smoke board, it repeats seat zero for all three arms.

Rows use zero-based seats and resource order wood, brick, sheep, wheat, ore. A first withheld offer's sender win after gating includes the gate's later decisions. The separate [single-offer held-out study](../holdout/README.md) follows send and pass with the same learned policy thereafter.
