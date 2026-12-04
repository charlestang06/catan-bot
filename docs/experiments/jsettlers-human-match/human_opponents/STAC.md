# Practice opponent on recorded human league decisions

The seven reserved STAC league boards supply 585 post-roll decisions with a recorded legal action and at least two action kinds to choose from. At each position we gave both V8 and the tournament opponent the same acting player's observation. The policies saw the player's hand, public board, recent visible history and full legal menu. Each prediction started from the recorded state to avoid carrying an unexecuted plan from an earlier prediction. The action-kind score credits choosing, for example, to build a settlement. The exact-action score also requires choosing the human's vertex. All 300 recorded paid builds and development-card purchases are included in the purchase comparison. [Dataset and board split](../../../../datasets/stac-decisions-v1/README.md) · [Snapshot scorer](stac_opponent.py)

## Integration feedback

The first wrapper let V8's normal funding and expansion plans override the human-trained spending model. The learned model selected the recorded action kind on 372/585 positions, compared with 336/585 for V8. The first wrapper matched 329/585. On 144 positions it chose a different kind from the learned model, and on all 144 it retained V8's kind. It matched 209/300 paid purchases to V8's 215/300. These measurements informed the change that lets the human model choose ordinary spending in Practice. The fitted parameters and the seven evaluation boards stayed fixed, so subsequent measurements on these boards are a replay following development feedback. [Practice policy](../../../../src/colonist_rl/planner/human_opponent.py) · [Fitted spending model](../../../../src/colonist_rl/planner/human_spending.json)

## Playable policy after the integration change

| Recorded human choice | Decisions | Current V8 matches | Tournament opponent matches |
| --- | ---: | ---: | ---: |
| First- or second-settlement vertex | 56 | 20 | 19 |
| Opening road edge | 56 | 22 | 25 |
| Post-roll action kind | 585 | 336 | 328 |
| Post-roll action, including target or trade terms | 585 | 245 | 234 |
| Kind of paid build or card purchase when the human made one | 300 | 215 | 227 |
| Exact paid action when the human made one | 300 | 148 | 148 |

The tournament policy changed 162 of V8's post-roll actions, including 110 changes in kind. Its recall improved for roads (104/150 versus 97), settlements (45/45 versus 43) and development-card purchases (50/77 versus 47). It also matched 52/174 decisions to end the turn versus 47 for V8. It matched fewer maritime trades (22/81 versus 47). Both policies matched 28/28 city purchases. Whole-board resampling gives a 95% interval of −0.9 to +9.7 percentage points for the 4.0-point gain on paid purchase kinds, and −7.0 to +3.5 for the 1.4-point decrease over all 585 decisions. [Scores by class and board](stac-opponent.json)

The underlying spending classifier was eligible on all 585 positions. The final policy used a different kind on 104 of them. The source identifies the human's realized choice at each position. Matching it measures behavioral similarity, while the effect on winning against a human requires games actually played with that policy. [Reproduction script](stac_opponent.py)

## Human trades

The seven boards also have 56 uniquely linked trade replies where the receiving human could afford either choice. Humans accepted 54. At those snapshots V8 with its previous trading rules accepted 45 of the 54 and strict V8 accepted 12. The prior rules accepted both real refusals and the strict rules declined both. From the active player's perspective, 17/56 completed human exchanges passed both the exact-purchase and public-score gates. Of the other 39 trades, 17 immediately preceded a paid purchase by the active player. These records give observed behavior for each actual offer. [Trade results by board](stac-results.json) · [Trade scorer](stac_trades.py)
