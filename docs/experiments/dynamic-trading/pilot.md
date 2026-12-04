# Repeated offers with the released V9 player

On four matched development boards, allowing up to three offers produced 54 second or third proposals from the focal player. Eleven were accepted and 43 were rejected. On three turns the focal player completed two player trades. In each arm it won boards 483100001 and 483100003 and lost the other two. Eight completed games measure feasibility and show concrete successes and failures, with too few boards to establish a win-rate effect.

| Focal player across four games | One offer per turn | Up to three offers per turn |
| --- | ---: | ---: |
| Submitted offers | 50 | 109 |
| Accepted offers it submitted | 15 | 25 |
| Second or third proposals accepted / submitted | 0 / 0 | 11 / 54 |
| Turns with two completed outgoing deals | 0 | 3 |
| Accepted follow-ups immediately unlocking a purchase kind | 0 | 1 |
| Focal wins | 2 | 2 |

A successful retry occurred on board 483100000, turn 14. Seat 3 refused one wheat for one sheep. Seat 1 then accepted two wheat for one sheep, and the focal player bought a development card that had just become affordable. Eight of the eleven accepted follow-ups occurred on turns where the first offer was rejected.

On board 483100001, turn 43, the focal player acquired wheat for sheep from seat 2. After building a road it gave wheat for sheep to seat 3. Its two domestic trades had zero net effect on its resource inventory. The outcome of a different sequence from that position is unknown.

The four stock controls reproduced all the archived outcome checks below, and the full action digest for board 483100000, seat 0 matched the independent [direct-policy replay](../e2e-v9/bridge-receipt.json). All 249 roll totals on common turns agreed within their pairs.

## Method

Four matched pairs use development boards 483100000–483100003, assigning focal seats 0–3 in order. Everyone starts with the released V9 opening, purchase, proposal and response policies. In the control each player can submit one directed offer per own turn. In the experimental arm only the focal player can submit up to three. Each new offer uses V9's current public beliefs and its own latest hand. A recipient who explicitly refuses is excluded for the rest of the turn. After an acceptance, the player may trade again with the same recipient or approach someone else. V9 can choose an ordinary action or end its turn whenever a quote fails to clear its usual value threshold.

The simulator sends each offer to the actual recipient policy and validates preconditions at settlement. The pilot checks that the proposer's hand after every reply matches the negotiated transfer, including an unchanged hand after refusal. Board and deck fingerprints must match within pairs, as must dice on common turns. Steals use the arena's turn and ordinal seed. Each control must reproduce the archived game's action count, turn count, final scores, winner, offers and completed trades.

“Unlocks a purchase” means an accepted extra offer added a purchase kind to the proposer's legal menu immediately upon settlement. The journal gives the actual subsequent purchases separately. Counts of improvements in affordability, proposals, and deals describe what happened under these rules. Four development boards and one opponent population have limited power to compare playing strength. Only the focal seat has extra chances to propose, so this experiment cannot predict what happens when everyone negotiates repeatedly.

## Reproduce

From the repository root, prepare V9 in a fresh directory. The preparation command prints the source path to use for the run.

```sh
srcdir=$(.venv/bin/python tools/prepare_e2e_v9.py runs/dynamic-trading/pilot-runtime)
env PYTHONPATH="$srcdir" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
    .venv/bin/python docs/experiments/dynamic-trading/pilot.py --workers 2 \
    --output /tmp/dynamic-trading-pilot.json
```

[Research runner](pilot.py) · [Per-game results and multi-offer turn journals](pilot-results.json) · [Archived control games](../e2e-v9/baseline-v9.json)
