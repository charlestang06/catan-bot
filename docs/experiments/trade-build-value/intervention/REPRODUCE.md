# Reproduce the single-offer continuation study

Use the study's frozen v5 source and corrected engine environment. From the repository root, run the following with one worker. The program is serial, and completed roots can resume from the manifest-keyed cache in `runs/trade-build-value/intervention`. The freeze step regenerates all 32 actual layouts, all 64 assignments and their future chance seeds, and checks the inference-source hashes. The roots and outcomes are persisted as public, compressed JSON Lines.

```sh
study=docs/experiments/trade-build-value
frozen=runs/second-tournament-replay/policy
mkdir -p "$frozen"
tar -xzf docs/experiments/second-tournament-replay/policy-source.tar.gz -C "$frozen"
export PYTHONPATH="$PWD/$frozen/src:$PWD/$study"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$study/intervention/study.py" freeze
.venv/bin/python "$study/intervention/study.py" roots
.venv/bin/python "$study/intervention/study.py" run
.venv/bin/python "$study/intervention/verify_saved.py"
```

The prefix follows the learned proposer, with the history-based ranker evaluating the same seat's first allowed post-roll window. Both proposers see the same warm finish-proof state, exact legal menu and actor-visible history. The root-selection pass finishes before any future outcomes are run. A candidate root must be the first actual divergence on the observed trajectory, and both recommendations must be sendable fallback offers after the incumbent and finish checks. Every qualifying root is replayed from setup before cloning to check its full actor-visible observation, earlier action trace and safe rankings against the stored record.

Each of four future chance seeds resets the still-undrawn deck, future turn-indexed dice, steal randomness and seeded heuristic tie choices. The current hand and previously drawn cards are already fixed. At each tape, all three branches clone the same full referee and warmed ordinary policies; policy evaluations receive the normal actor projection. One arm dispatches the learned offer, one the history-based offer, and one consumes the proposal opportunity without offering. Opponents independently select a legal response under the same policy. All later focal proposals, ordinary actions and responses use the learned scorer and standard v5 play. The runner checks terminal winners, matches all common-turn dice for every pair of arms, and never forces an offer to execute. It records the actual first paid action or absence of one on the root turn, including after abstention.

The resulting unit of comparison is one qualifying board-seat-state under one future chance seed. Each paired win difference resamples complete qualifying physical boards 20,000 times, retaining every selected seat and tape from each board. The intervals quantify board-level variation for this conditional set of states. The four futures per origin improve the resolution within that origin. [Frozen question and sampling plan](../diagnostic-protocol.json) · [Public assignments and source hashes](manifest.json)

The main study repaired its independent smoke verifier's reference binding after the first diagnostic manifest. This single-offer study uses the same shared table implementation. Its [first manifest](pre-repair-manifest.json) is preserved. Only the primary trial and inference-lock hashes changed; all 32 board identities, 64 slots and 256 potential future seeds stayed identical. The updated runner reselected all origins and required byte-for-byte equality of both complete 64-assignment root files before starting continuations.

An exploratory recipient analysis joined the proposed partner in the frozen root to the terminal winners on the send and pass branches. For each policy, the pass branch uses the same intended recipient as its paired send. The analysis resamples all tapes and selected seats from a board together. Run `.venv/bin/python "$study/intervention/recipient_outcomes.py"` from the repository root to regenerate the [recipient win counts and intervals](recipient-outcomes.json).

The verification command reruns `study.py verify`, which recomputes aggregate win statistics and all confidence intervals from the 468 saved outcomes, then independently replays all 12 terminal outcomes at the prespecified first root. It also regenerates three public analyses. `first_road.py` follows the road through the focal player's next two turns on all four tapes. `refused_offer.py` compares the first declined full offer with a different winning seat against its matched pass, authenticating both terminal traces and all common dice. `recipient_outcomes.py` recomputes the recipient comparisons. Each generated artifact must match the saved bytes. [Checksums and verification coverage](verification.json)
