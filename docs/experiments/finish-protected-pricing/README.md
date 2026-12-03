# Finish-protected domestic pricing

The ordinary planner had eight points and could win by exchanging three wheat for wood at the bank, then building road 23 for Longest Road. The frozen priced proposer offered a brick and a wheat for ore before the planner acted. All four branches below start from the same public observation on board 198724100, seat 2, version 263.

| Proposal and response | Executed actions | Focal points at turn end |
|---|---|---:|
| Frozen price, suppress the offer | Bank trade, road 23 | 10, win |
| Frozen price, guarded recipient rejects | Bank trade, road 23 | 10, win |
| Frozen price, incentive recipient accepts | City 52, end turn | 9, game continues |
| Protected price, proposer abstains | Bank trade, road 23 | 10, win |

The saved prefix contains 248 engine actions, 15 intervening offers, and the original chance seed. It comes from the priced arm of the hard-table journal at Git commit `de45b37618d32e241959b3c993fa0b39ce83a488`. After replaying the prefix, the witness applies the original four controlled hands and reconciles the bank and beliefs. Each branch checks its entire public root against the frozen observation before the policies act. [Recorded execution](witness-result.json) · [Frozen public root](winning-root.json)

A second archived public decision comes from the hard-incentive promotion panel on board 198724200, seat 0, version 311. Both priced selectors offer two wood for ore there. [Nonwinning public root](nonwinning-root.json)

From the repository root with its pinned simulator installed, reproduce all four branches and run the policy regressions.

```sh
PYTHONPATH=src python -m tools.finish_protected_trade_witness
PYTHONPATH=src python -m pytest -q tests/test_finish_protected_priced_trade.py
```

Instantiate `PlannerPolicy` from `colonist_rl.planner` once per seat per game and use its `propose(view)` and `act(view)` methods. It checks the current public finish solver and any valid finish continuation already carried by that planner. Search has the ordinary planner's deterministic work limit. If it finds no proof, the priced offer remains eligible.
