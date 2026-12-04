# Does a first-arrival forecast improve road direction?

**Keep released v8.** Both policies won 25 of 64 fresh games. Redirecting six paid roads gained a win and lost a win. By the end of these six games, v8 built the alternative’s nominated site three times; the experimental player built it five times. In four of the same pairs, stock built its original target and the experimental player surrendered that site to a rival. The 95% paired interval on wins was −4.69 to +4.69 percentage points. The separate reserve stayed closed. [Full-game results](screen-summary.json) · [Both destinations in the six changed pairs](destinations.json)

The experimental player compares paid roads before committing the wood and brick. It retains the active v8 planner, compares which destination each road opens and asks who might acquire that vertex or close it from next door. A new direction must preserve the current award and the points v8 can already finance. On a switch, the player carries its new vertex and route into future turns. [Player](player.py) · [Locked comparison and advancement criteria](PROTOCOL.md)

## What the agent gained and gave up

The 64 boards produced 280 ordinary paid-road choices and 167 menus that the rule compared, including 157 ordinary destination menus and ten equal-award menus. Each board had at least one comparison. All six changes were ordinary paid roads. Stock and the challenger won 12/32 each against three peer planners and 13/32 each against the field containing two specialists. Two peer games changed, flipping one win in each direction. Four specialist games changed without moving the focal win count. [Complete priced menus and final outcomes](screen-games.jsonl.gz)

| Fresh board | Stock site → new site | First occupant of new site, stock / changed | First occupant of stock site, stock / changed | Effect on focal win |
| --- | --- | --- | --- | --- |
| 811372003 | 16 → 40 | Focal 59 / focal 39 | Rival 13 / same rival 13 | Both lost |
| 811372012 | 23 → 21 | Focal 44 / focal 28 | Focal 28 / rival 30 | Lost a win |
| 811372019 | 4 → 28 | Open / focal 55 | Focal 51 / rival 52 | Both won |
| 811372032 | 6 → 48 | Focal 50 / focal 30 | Focal 26 / rival 21 | Gained a win |
| 811372033 | 47 → 53 | Open / open | Open / open | Both lost |
| 811372059 | 12 → 43 | Rival 29 / focal 23 | Focal 23 / rival at neighboring 3 on 18 | Both lost |

The table shows absolute table turns. All six alternative sites were open at the eight-turn cutoff in both branches. The model’s early risk difference sometimes represented a later loss of access, and the player's ability to preempt it changed when it invested elsewhere. On 811372012 stock secured both sites, taking 23 first. Redirecting to 21 accelerated that purchase by 16 turns and handed site 23 to an opponent two turns later. The focal seat finished on seven. On 811372032, giving up 6 allowed the focal seat to settle 48, 52 and 24 on turns 30, 42 and 54 and win on 74. On 811372059 the challenger won the race for vertex 43, although a different opponent then reached ten. These positions can be used to test the value of securing one site before another and the value ceded to rivals. [Observed stock sites, alternative sites, forecasts and all subsequent focal settlements](destinations.json)

## The road toward vertex 31

On turn 43 of mixed board 811361011, seat 1 could take Longest Road with edges 7, 8, 31 or 39. All four produced a trail of length five for six victory points. Released v8 chose 7. The earlier search chose 39 to open settlement 31 and projected acquisition in three of four worlds by its five-round cutoff. This study's shorter forecast starts immediately after payment and measures the first closing settlement in the next eight table turns, including the current one. Both original full-game action and offer histories reproduced. The projected and native post-road probabilities matched for both edges. [Earlier search](../../v8-road-continuations/search/README.md) · [Reproduced root, public forecast and actual occupants](archive.json)

| Paid road | Seat 1 settles exactly 31 | Seat 1 closes from next door | Rival settles exactly 31 | Rival closes from next door | Still open at eight |
| --- | ---: | ---: | ---: | ---: | ---: |
| 7, released planner | 0.33% | 5.01% | 0.23% | 10.08% | 84.34% |
| 39, earlier alternative | 3.72% | 4.23% | 0.23% | 10.00% | 81.82% |

The new policy retained edge 7. On the edge-39 branch the forecast identified seat 3 as the only rival with a positive probability of closing the site. It put only 10.00% on that seat building next door and 5.69% on any closure at turn offset two. Seat 3 actually settled at 32 on turn 45. On the edge-7 branch the window expired with 31 open. Seat 1 closed it from adjacent vertex 30 on turn 51, built settlement 24 on 79 and won on 95. The earlier alternative also settled at 30 on 51 and lost on 77. The retained road won this original game, although the most likely forecast for either road was that 31 would stay open. [Original branches and seat-specific first arrivals](archive.json)

V8 already remembered vertex 30 before the road purchase. It was the only connected settlement site. Road 39 connects vertices 30 and 31 directly, so the player could never build both settlements. Its remaining hand before the purchase was one wood, one brick and one sheep. Either award road left just the sheep. This choice traded off two mutually exclusive future destinations. The new edge made 31 connected alongside 30. The public forecast credited a 5.43% chance of settling at 30 within the window following edge 7. Following edge 39, it assigned 4.03% to vertex 30 and 3.72% to vertex 31. [Live destination memory, public hand and exact adjacency](retained-site.json)

## What changed in the rival’s decision

The closing player at seat 3 was itself stock v8. At the root it had four resources and was one road away from vertex 32. The acting player’s public bounds ruled out wood, sheep and ore in that rival hand. It could also see that the rival held one development card. Two Year of Plenty cards remained among twenty unobserved cards, giving a ten-percent prior under a uniform allocation. The actual face was private until played. Ten opponent decisions after the road purchase matched. On turn 45 the rival rolled a seven, moved the robber to tile 17 and took a wood from seat 2. Its hand before playing Year of Plenty was one wood, two brick and four wheat on both branches. Against road 7 it requested two sheep, built road 41 and ended. Against road 39 it requested wood and sheep, built the same road 41 and paid for settlement 32. The intervention therefore changed how an opponent spent a card already in hand. This mechanism check uses the actual opponent hand only after the game. [Public evidence at the root, both native responses and observed private cards](rival-response.json)

## Does the block repeat?

Six new shared dice and theft sequences started at the same historical decision, with its actual hidden hands and deck. Forcing edge 39 while keeping the old plan for settlement 30 produced **zero** purchases of vertex 31. Replacing only the destination memory with 31 as well as buying edge 39 produced **four**. The same rival at 32 closed the other two. In three of the four successful cases the focal player settled on turn 47, four table turns after the intervention. On the fourth it settled on turn 55. [All three branches on every chance sequence](anchor-futures.json) · [Prospective scope and interventions](ANCHOR-FUTURES.md)

| Decision on the six additional futures | Exact vertex 31 by eight | Seat 3 at 32 by eight | Exact vertex 31 by finish | Focal wins |
| --- | ---: | ---: | ---: | ---: |
| Edge 7 with existing plan | 0/6 | 1/6 | 0/6 | 0/6 |
| Edge 39 with existing plan | 0/6 | 2/6 | 0/6 | 0/6 |
| Edge 39 with target 31 remembered | 3/6 | 2/6 | 4/6 | 1/6 |

On the original chance sequence edge 7 won and both edge-39 branches lost. The six new futures describe one selected public position with one hidden starting state. They establish that within this position, changing only the destination memory can change where the road ends in actual play. The current public forecast has no explicit intended destination among its inputs. At the root it assigned the same 3.72% exact-site estimate for either way of continuing after road 39. A future predictor can learn separate arrival rates for a connected site competing with the current plan and for the site the player has committed to buy. [Registered assignments and source inputs](anchor-freeze.json)

## Reproduction

Use a clean local checkout pinned to `63b5c19e` with this experiment directory copied into it and the project's Python environment. The source and both 64-board schedules are fingerprinted. `run` regenerates outcomes, `check` verifies the paper trail and `replay` plays representative games again. [Main runner](study.py) · [Frozen sources and boards](freeze.json)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-destination-race/roads
python "$lane/study.py" run --stage screen --workers 3
python "$lane/study.py" replay --stage screen
python "$lane/study.py" replay --stage archive
python "$lane/destinations.py" check
python "$lane/anchor_futures.py" run --workers 2
python "$lane/anchor_futures.py" replay
python "$lane/retained_site.py" check
python "$lane/rival_response.py" check
```

On first use, the native arena stopped at its check of the intervention count. The player had appended a decision without incrementing the matching telemetry counter. The corrected player increments the count at the same line where it records the existing switch. Removing that one line from the corrected source reproduces the initial player hash. The original schedules, thresholds, forecasts, actions and memory updates are identical. The supplemental runner also needed its own directory at the start of the Python module path for spawned workers. Both corrections preceded completed new result panels. [Initial registration](freeze-initial.json) · [Correction record](harness-repair.json)
