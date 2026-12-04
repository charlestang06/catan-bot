# Can Year of Plenty finish the game this turn?

The standard v8 finish search covers paid roads, settlements, cities and maritime exchanges. Another guard handles the Road Building card. This experiment adds an exact legal Year of Plenty choice before up to four paid actions. For each card pair, search at most 192 projected steps. A positive result specifies what to take, which resources to exchange and where to build. The controller checks each move against the actual simulator menu. A failed bounded search means it found no route within this budget.

One constructed regression exercises the bank step. A nine-point player has one sheep, three ore, a 2:1 sheep port and an upgradeable settlement. Taking one sheep and one wheat, exchanging the two sheep for a second wheat, and building the city reaches ten. Neither the trade nor the city was available before playing the card. This checks the intended mechanism separately from counting natural opportunities or full-game wins. [Checked example and experiment code](study.py)

The natural experiment takes 96 previously played stock-v8 boards, balanced across seat and lineup. Every game with a predicted finish must actually complete that turn in the corrected simulator. Every game without a predicted finish must reproduce the entire earlier stock trace. Separately, the STAC audit counts recorded human post-roll menus that contain a playable card at seven to nine known points and inspects whether the same bounded planner can find a legal projection. These observations cannot provide a human counterfactual. [Protocol](PROTOCOL.md)

## A game stock lost one turn later

On archived mixed board `999342111`, seat 3 reached its turn 85 on nine points. Both policies chose to play Year of Plenty. The alternative found the card choice by searching forward through choices available only after playing it. [Exact actions and matched outcomes](boards.jsonl.gz)

Across these 96 archived assignments, stock won 29 and the card search won 30. Only three boards presented a qualifying card, across eight distinct decisions. At four of those decisions an existing finish took priority. The winning board above was the only game in which the search intervened. The separate 12-game STAC sample contained just four qualifying decisions, all at seven points, and the search found no guaranteed finish in any of them. [Archive and human menu counts](results.json)

The archived win triggered the predeclared independent check on 64 new boards. Stock and the card search won the same **25/64** games, including 9/32 against three v8 peers and 16/32 in the mixed lineup. Only one fresh board offered a playable late card, across two menus, and neither menu yielded a proof. Its frequency and average effect against these opponents remain uncertain. [Frozen independent assignments](fresh-freeze.json) · [Independent results](fresh-results.json)

The simulator certifies each winning sequence played. The search is conservative about how many cards are left in the bank. For example, a menu offering a pair of wood proves at least two wood are present, even when the player takes a different pair. The search currently uses the selected pair and existing bank bounds, leaving that additional public information unused. The fixed depth, per-pair work budget and seven-point eligibility threshold can also hide a win.

The eligibility check added less than one microsecond at the median on sampled normal menus without a playable late card. Across four eligible historical human views, the additional CPU time to search ranged from 0.50 to 98.47 ms. The archived winning decision took 72.02 ms CPU time. The machine was running concurrent simulations during measurement. [Latency and replication](LATENCY.md)

Run `study.py replay` to reproduce the archived win, verify its common prefix with stock, and recount the 12 human games. Run `fresh.py check` to verify the independent board journal against the frozen candidate and assignments. Both use the repository's `.venv/bin/python` with `PYTHONPATH=src:.` from the repository root. Their `run` modes regenerate the corresponding panels. [Archived evaluator](study.py) · [Fresh evaluator](fresh.py)
