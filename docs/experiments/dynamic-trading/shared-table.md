# Repeated offers at a table where all four players can negotiate

On eight matched boards, the focal player won two games when it could submit up to three offers and one game when it stopped after one. It gained two wins and lost one. All 16 games finished, and all 492 roll totals on common turns matched. With eight boards and three reversals, the direction of any win-rate effect remains uncertain.

| Focal player across eight games | Stops after one offer | Can submit up to three |
| --- | ---: | ---: |
| Offers it submitted | 100 | 209 |
| Its offers that became deals | 35 | 61 |
| Second or third offers accepted / submitted | 0 / 0 | 27 / 111 |
| Turns on which at least two of its offers were accepted | 0 | 13 |
| Wins | 1 | 2 |

Rivals used the opportunity in both arms. They submitted 577 offers with the one-offer focal player and 552 with the three-offer focal player, including 269 and 262 follow-ups respectively. They completed 194 and 177 deals on their own turns. The changed focal decisions lead the table to different positions, so opponent trading volume can differ even though opponents use the same policy.

## Method

Each of eight fresh development boards has two complete games. In both games the same three opponents use released V9 to price, accept and reject offers. Each opponent can propose up to three directed deals on its own turn. The focal seat follows the same policy, with one experimental difference. It voluntarily stops after one submitted offer in the control and can submit up to three in the other game. All four players see the same legal trading opportunities in both games. A rejection rules that partner out for the rest of the turn. After an acceptance the policy can approach the same partner again. Each quote can offer one or two cards for one requested card.

Boards 489670000 through 489670007 each receive one focal seat, cycling through seats 0 to 3 twice. Chance seeds are four times the board number plus the focal seat. Each pair shares its board, initial deck, turn-indexed dice and turn-and-ordinal steal seeds. The runner verifies matching physical boards, decks and common roll totals. It checks every offer's active player, respondent, budget and exclusion after refusal, and both parties' resource changes after every reply. Final scores, winners, per-seat counts, action digests and chance identifiers are in [the game archive](shared-table.json).

A gain is a board the focal player wins only when allowed to submit three offers. A loss is a board it wins only when stopping after one. Each submitted or completed offer is counted under its proposer. The comparison measures the focal policy in one fixed opponent population on eight boards.

## Reproduction

From the repository root, prepare the released player with the current evaluation adapter, then run the matched games.

```sh
srcdir=$(.venv/bin/python tools/prepare_e2e_v9.py runs/dynamic-trading/shared-table-runtime)
env PYTHONPATH="$srcdir" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
    .venv/bin/python docs/experiments/dynamic-trading/shared_table.py \
    --workers 2 --output /tmp/shared-table-replay.json
cmp /tmp/shared-table-replay.json docs/experiments/dynamic-trading/shared-table.json
```
