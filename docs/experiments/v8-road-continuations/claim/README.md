# Can v8 buy three or four roads and claim the award before ending its turn?

The experimental actor searches for a complete paid claim from the current hand. It considers six or more points and keeps stock’s card plays and certified wins. Each additional road must be legal on the current board and paid with one wood and one brick, with sufficient physical road pieces left. The search checks all shorter alternatives before reporting the first three- or four-road route. A second public geometry and spending projection must award the road before the actor can switch. Recheck every subsequent road in the native menu. Search is bounded at 2,400 distinct edge sets. [Player](claim.py) · [Predeclared guards, paired schedule and promotion conditions](PROTOCOL.md)

## Fresh whole games

Stock and the multi-road policy produced identical complete histories on **32 fresh boards**, winning 15 each. Both won 5/16 against three v8 peers and 10/16 against the mixed field. Only two boards had even one eligible six-point hand with three raw wood/brick pairs. With zero changed histories on 32 independent assignments, the one-sided 95% upper bound for the frequency of a change on comparable boards is 8.94%. [Full assignments and guards](screen-games.jsonl.gz) · [Field-specific outcomes and paired tests](screen-summary.json)

On the only fresh board where the actor proved a longer claim and then deferred to stock, both branches actually captured Longest Road that turn. From seven points on turn 91 of board 811355027, stock spent four wood/brick pairs on edges 61, 65, 63 and 64. Both plans cost four roads in actual play, so this comparison tests where to commit those roads as well as when the award changes hands. [Exact public root and three matched complete branches](protected-case.json) · [Reproducible case experiment](protected_case.py)

## Two observed claims from human games

On turn 71 of league game `s2-league1-game1`, seat 1 had seven points and four pairs of wood and brick. The player reached a rival’s six-edge trail with three legal paid roads and overtook it with the fourth. A post-Knight position would have a different robber and possibly another resource. [Step-by-step native menus and scoring receipts](mechanics.json)

In a second held-out game, `s2-leagueM-game2`, seat 3 had eight points and three brick on turn 73. A preceding exchange had left six wood. Both third edges took the award and reached ten with three wood and two wheat left. [Native winning decisions and alternate legal ending](mechanics.json)

Across the twelve historic league games, five of 1,597 normal economic snapshots met the hand, score, pieces and award eligibility requirements for a search. Two development snapshots could not reach the required trail with the available number of road pieces and raw resource pairs. These are player-view forecasts on the normalized native history. [Historical reachability audit](mechanics.json) · [Source coverage and normalization](../../../../datasets/stac-decisions-v1/README.md)

A separate retrospective scan allowed guaranteed port or bank exchanges before the first paid road. It found four menus on three held-out turns, adding one turn to the two with a raw-pair claim. On that additional turn, 81 in `s1-league3-game3`, seat 3 could exchange three wheat for wood and acquire the award with roads 0, 1 and 16. On the three-road winning turn in `s2-leagueM-game2`, the earlier real compound exchange furnished three brick from six sheep. The route was provable once the purchased brick appeared in the acting hand. [Port-funded coverage, exact routes and observed choice](prepayment.json)

The earlier 96- and 64-board road studies saved 37 and 22 naturally observed equal-length award road menus. Every saved menu already had a one-road claim, which rules out a shortest three- or four-road requirement. The journals omit other kinds of decisions; they cannot supply an unconditional rate for those 160 boards. [Archive eligibility by panel](mechanics.json)

## Reproduction

Use the pinned stock Python environment and study checkout. The human script verifies every stored source row against the partition digests and the verified before-action legal menus. The paired study checks the complete source fingerprint, schedule, native outcomes and first divergence. `check` verifies the result journals and `replay` independently reruns one peer and one mixed assignment. `lock` only creates a new manifest if none exists. [Raw source hashes and assignments](freeze.json)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/v8-road-continuations/claim/study.py run --stage screen --workers 2
.venv/bin/python docs/experiments/v8-road-continuations/claim/study.py replay --stage screen
.venv/bin/python docs/experiments/v8-road-continuations/claim/mechanics.py check
.venv/bin/python docs/experiments/v8-road-continuations/claim/prepayment.py check
.venv/bin/python docs/experiments/v8-road-continuations/claim/protected_case.py check
.venv/bin/python docs/experiments/v8-road-continuations/claim/protected_case.py ending
```
