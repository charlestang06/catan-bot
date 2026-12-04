# Does following v8’s actual purchases improve game outcomes?

The continuation candidate won **39 of 128 boards (30.47%)**, reproducing stock v8’s full action trace on all 128. Waiting-cost pricing and the four-turn Army rule each won 38. The one extra win over both earlier rules came on the same mixed-field board. The candidate failed the prespecified promotion gate. [Full scores](summary.json)

| Opponents | Boards | Stock v8 wins | Waiting-cost wins | Four-turn Army wins | Continuation wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 64 | 15 | 15 | 15 | 15 |
| v8 and two specialists | 64 | 24 | 23 | 23 | 24 |
| Total | 128 | 39 | 38 | 38 | 39 |

The paired gain over each previous rule was **0.78 percentage points** (one gain, no losses, 95% bootstrap interval 0.00 to +2.34, exact two-sided *p* = 1). Against stock, the observed difference and both bootstrap bounds were zero because every paired outcome was identical. In 128 independent boards with zero observed purchase changes, the one-sided 95% binomial upper bound on their frequency is 2.31%. This screen included simulated rivals in both fields. [Paired comparisons by field](summary.json)

In 49 games, the focal player reached a decision where it could afford either the planned settlement or a blind card. Eight of those positions activated the public-world forecast. Five quotes stayed within the tie band and three cleared the threshold in favor of settling. The continuation chose settlement in all 49, the four-turn rule bought one card and waiting-cost pricing bought three. Among the 49 eligible boards, the continuation built its next city within four own turns in 19 cases, held Army at game end in six, and saw a rival finish within four own turns in six. [All eight forecasted positions](decisions.json)

## What changed on the board

- **The sole win flip came from reaching the exact vertex that later became the winning city.** On mixed board `998731123`, seat 1 and seat 3 had each played two Knights, with Army still unclaimed. On turn 51, the public rollouts estimated a 38.6% focal win chance for settling vertex 12 and 24.6% for buying a card. Stock and the continuation settled there, later claimed Army on turn 75 and won by upgrading vertex 12 on turn 79. Both earlier rules bought Road Building. Seat 1 then settled adjacent vertex 13 on turn 71, blocking its own route to 12. Seat 2 claimed Army and seat 3 won on turn 85 with the focal player at six points. A rollout evaluating a road purchase needs to preserve which vertex its roads actually deliver. [Matched position records](decisions.json) · [Complete game journal](games.jsonl.gz)
- **Winning the contested award changed which rival won.** On peer board `998731064`, seats 0 and 1 each had two Knights. Waiting-cost pricing drew a Knight on turn 34, took Army for seat 0 on 38 and held it through game end. Seat 0 recovered vertex 39 on turn 62 and never built another city. Seat 3 won on 101. Settling immediately allowed seat 0 to build a city on turn 70, but seat 1 took Army and won on 91. Focal win rate records a loss on both paths. [Matched position records](decisions.json)
- **One card-first win was faster.** On peer board `998731116`, waiting-cost pricing drew a Victory Point on turn 40, recovered vertex 48 on 44, and won with Army on 80. Stock and the continuation settled on 40, built a city on 44, and won with Army on 104. Both wins count equally in the strength test. [Matched position records](decisions.json)
- **A Knight can delay a city even when the target remains available.** In an exploratory follow-up, we forced the other legal purchase on the first forecasted board where all four policies settled. On peer board `998731026`, seat 1 already owned Army. Drawing the Knight on 43 delayed vertex 34 until 47 and the next city from 55 to 63. Seat 1 retained Army and lost 9–10 to seat 2 on turn 84 under either purchase. The extra fork is outside the 512-game strength comparison. [Native fork and action digests](agreement-fork.json) · [Replay code](agreement_fork.py)

## How the games were tested

Each policy plays all 128 fresh boards through a native game end. The unit of comparison is one board and its assigned focal seat. Each of the eight combinations of focal seat and opponent field has 16 boards. The mixed field contains one v8 player, an ore–wheat–sheep specialist and a port specialist. The peer field contains three v8 players. The focal seat trades normally, carries its planning memory from setup, and can replace only the first eligible stock settlement. The four arms receive the same physical board, original shuffled deck, indexed rolls and indexed steals. [Prespecified comparison and thresholds](PROTOCOL.md)

The forecast plays both purchases in eight paired worlds sampled from public information and uses v8 for all four seats. The mixed field tests that assumption against two specialists. The actual first card, all four final scores, changes of Army ownership, and subsequent city and site builds come from the native engine. Each arm was run from setup in its own game. The verifier checks every decision change against its legal public quote and the shared action prefix. If two policies chose the same move, every action and offer as well as the final record must match. [Forecast assumptions](../METHOD.md) · [Registration](schedule.json) · [Scoring and gameplay source receipts](freeze.json)

All 352 layouts in the full-game, separate decision and post-award panels were distinct from each other and the 5,565 prior layouts found in the registration audit. The complete-game board journal contains four score and action-trace records, the eligible forecasts, development draws and post-choice purchase receipts on every applicable board. Paired 95% intervals resample whole boards within seat and field. The exact paired sign test uses only focal win-versus-loss switches. A different winning opponent is a separate outcome. [Native game journal](games.jsonl.gz) · [All field and comparator scores](summary.json) · [Purchases and forecasts from individual games](decisions.json)

The three historical controls began in a checkout that passed their original immutable source check. A concurrent edit to the checkout caused the same guard to reject the first attempt to start the challenger, before it played any boards. The challenger runs, scoring and replays used a clean export of the registered revision. All four arms replayed identically on the four preregistered example selections (998731000, 998731001, 998731064 and 998731123). An additional native replay of all three historical policies on boards 998731064–071, one board in each field and seat, reproduced every action, offer, quote and game record from the original checkout. [Control replay check](check_controls.py) · [Control audit receipts](control-audit.json)

## Reproduction

Use the locked project environment and gameplay source at `262e7104923665f471d9c90c81bacb340b47218d`. If the working checkout has newer planner or training edits, export that revision into an empty scratch directory and copy this experiment folder into the export. Run there with `PYTHON` set to the original project's absolute `.venv/bin/python`, `GIT_DIR` set to its absolute `.git` path and `GIT_WORK_TREE` set to the export. The historical tournament trade policy loads a file from a pinned Git object. The collectors verify the original native and gameplay dependency hashes at startup. The first two commands below verify the complete journal and independently recount wins and losses. The next two replay the registered native sample and the retrospective forced purchase.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
dir=docs/experiments/army-purchase-continuations/arena
"${PYTHON:-.venv/bin/python}" "$dir/study.py" score
"${PYTHON:-.venv/bin/python}" "$dir/positions.py" verify
"${PYTHON:-.venv/bin/python}" "$dir/study.py" replay
"${PYTHON:-.venv/bin/python}" "$dir/agreement_fork.py" verify
```

To collect all 512 physical games again, pass the same temporary `--work` directory to `baseline.py collect`, `study.py collect` and `study.py finalize`, in that order. The two collection passes can run independently. The registration documents name the engine, policy, random schedules and source digests used for these runs. [Historical-policy runner](baseline.py) · [Candidate run and scoring](study.py)
