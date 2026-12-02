# Catan experiment wave

Use the corrected simulator and the existing player observation and action
contract. Each lane starts from the race-to-ten results commit `ab27a511`.
Each result reports complete board blocks, exact action identity, the actual
decisions that changed, and the coverage limits. Whole-board pairing is the
unit for gameplay contrasts.

| Worktree | First comparison | Board roles |
| --- | --- | --- |
| `cytang/wave-turn-proof` | Certify deterministic same-turn wins and separate discovery from route execution. Use Race-22 and Race-31 for regression, plus a fresh near-win opportunity screen and matched games. | Fresh boards from 169010000–169010011 |
| `cytang/wave-strategy-controller` | Compare fixed city/development, expansion/port, and road/award approaches with raw. Test whether starting public geometry predicts a useful strategy choice before spending terminal-win search compute. | Fixed TRAIN 169020000–169020011, optimization 169020020–169020035, held-out 169020100–169020111 |
| `cytang/wave-action-effects` | Branch legal bank, BUY, and pass roots before seeing outcomes. Compare a paired difference fit with a public analytic model, a state-only control, and a small bounded search. | TRAIN 169030000–169030011, holdout 169030100–169030107 |
| `cytang/wave-trade-externality` | Compare the incumbent trade response, a score-based veto and a public build-opportunity veto. Audit from real incoming offers and run the same offer-enabled gameplay for all three arms. | Audit 169040000–169040007, pilot 169040100–169040111 |

The branch audits use simulator state only to execute branches and measure
outcomes. Every action scorer and continuation policy receives its own
observation. Keep openings and ordinary moves fixed when testing an incoming
offer response. Keep offers disabled for the other three lanes.

Use the initial diagnostics to decide whether a lane merits further training
or an independent confirmation. Report a flat or negative result with its
observed coverage. Keep separate implementations opt-in so future combinations
can be tested against their component controls on new boards.

The finish portfolio had five more exploration wins than raw, and the
turn proof converted two additional fresh same-turn chances. Compare
finish, finish with turn proof, raw, and the trading heuristic on
169050000–169050011. Keep that panel separate from all four initial lanes.
