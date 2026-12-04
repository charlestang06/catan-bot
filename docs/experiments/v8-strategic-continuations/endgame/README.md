# Four-player planning at robber and trade decisions

Both interventions finished with **25 wins on 96 boards**, against **26 for stock v8**. Each lost one stock win and gained zero. The robber model sometimes identified a real imminent threat, and a trade refusal delayed a winning rival, but neither produced a new focal win on the original matched games. Both missed the frozen threshold for independent confirmation. The 128 reserved confirmation boards were not played.

This experiment compares released v8 with two players that simulate a short race to ten using the focal player's public observation. The robber player can change a victim, the blocked hex, or both. The trade player can accept or reject a real incoming offer, or hold, send or redirect a real outgoing offer at its original price. Each player intervenes once per game at its first material disagreement with stock. The peers field contains three release copies. The mixed field contains a release copy, an ore–wheat–sheep specialist and a port specialist.

A previous visible-score rule sent the robber after a different opponent seven times on 64 fresh boards. It gained one v8 win and lost two, both to the rival v8 would otherwise have robbed. The new experiment prices the original victim, all three rivals and the focal player's own next scoring opportunities together. The public actor and the full-game evaluator are separate files. [Prior exposed regressions](../../v8-mid-late-priorities/agent/README.md) · [Frozen protocol](PROTOCOL.md) · [Projected rules and omitted moves](MODEL.md)

## Full games

| Field | Distinct boards | Stock wins | Robber wins | Trade wins |
| --- | ---: | ---: | ---: | ---: |
| Three v8 peers | 48 | 5 | 4 | 5 |
| V8 and two specialists | 48 | 21 | 21 | 20 |
| Combined | 96 | 26 | 25 | 25 |

The journal contains 288 completed policy-and-board outcomes on 96 physical boards. A candidate that follows stock throughout can share its identical trace. For both comparisons the win difference was −1.04 percentage points with a paired 95% bootstrap interval of [−3.13, 0.00]. One flipped win per arm gives little information about the underlying effect size. All unchanged games reproduced the stock action-and-offer trace. Stock won five peer games on this particular 48-board panel. The older, separate 256-board peer benchmark yielded 62 focal wins, which is a better baseline for describing release strength. [Paired results](screen-summary.json) · [Complete compressed journal](screen-games.jsonl.gz) · [Older release benchmark](../../v8-mid-late-priorities/agent/README.md)

| Real decision | Total menus on arm trajectories | Late menus evaluated before first intervention | Changes | What happened in the simulator |
| --- | ---: | ---: | ---: | --- |
| Robber | 410 | 135 | 8 | All eight changed hex. Seven also changed victim. |
| Incoming offer | 479 | 90 | 26 | Every change turned a real acceptance into a rejection. |
| Outgoing offer | 647 | 145 | 3 | Two offers that stock opponents rejected were suppressed. The third redirected an accepted offer, and the new partner also accepted. |

On all eight robber changes the simulation predicted a higher focal finish share or lower rival finish share. On the resulting games the change bought one additional focal turn on one board and gave one up on another. The trade arm bought a turn on one board. On **24/26 incoming vetoes**, the predicted finishing probabilities for all four seats were identical under both choices. On 23, every probability was zero. Those vetoes followed the secondary point-gain estimate. This is a specific weakness of using a short horizon to value a transaction that may change several later purchases. [Root-by-root outcome and forecast comparisons](screen-cases.json)

## What the actual decisions reveal

- **A steal preserved a turn without converting it.** On peer board 811210030, seat 3 held ten ore and one sheep at four known points. Stock robbed seat 1, the seven-point public leader, and seat 2 won on turn 64. The alternative moved the robber from hex 17 to hex 5 to steal from seat 2, who showed six with three unplayed development cards. Seat 3 returned on turn 65, but seat 2 still won on 68.
- **The wrong victim cost a nine-point player the game.** On peer board 811210084, seat 2 held two wood at nine known points. Stock blocked hex 3 and robbed seat 3, who was next and showed seven points with three unrevealed development cards. The model saw a focal finish in 2/24 worlds by instead blocking hex 16 and robbing six-point seat 0. It predicted zero immediate seat 3 finishes under either choice. Stock eventually won on turn 72. The alternative let seat 3 win on turn 69.
- **Helping a rival score can help the focal player more.** On mixed board 811210019, the seven-point focal player could exchange one sheep for wood and wheat from a three-visible-point proposer. The model forecast zero winning continuations for every seat in both branches. It vetoed the deal because the proposer could score sooner. Stock accepted and won on turn 71. The veto left the focal player at six at game end, and the proposer won on turn 68.
- **A trade refusal delayed a genuine threat.** On peer board 811210054, the eight-visible-point proposer offered two sheep for one brick. The modeled chance of the proposer finishing fell from 11/24 worlds to 2/24 if v8 refused. In stock the proposer won immediately on turn 88. Refusing gave v8 another turn, but the same rival won on turn 92.

These observed branches support testing human-like interventions against the focal player's ability to convert an extra turn. The projection permits one bounded economic choice per active turn and excludes maritime trades. In the championship corpus, 62/105 winners used a bank or port exchange before their final public scoring event. That omission can hide both a rival's threat and the future value of resources v8 receives. [Scope of the predictive model](MODEL.md) · [Championship evidence](../TOURNAMENT.md)

## Additional futures from the exact same decision

We took the first two changed boards for each of robber, incoming and outgoing, then replayed each exact decision with two fresh sets of subsequent dice and steals. This gives 12 pairs from six decision states, sharing the realized starting hands and development deck at each root.

| Mechanism | Paired futures | Focal wins gained / lost | Extra next turns bought / surrendered |
| --- | ---: | ---: | ---: |
| Robber | 4 | 0 / 0 | 0 / 0 |
| Incoming trade | 4 | 1 / 0 | 0 / 0 |
| Outgoing trade | 4 | 0 / 0 | 0 / 0 |

The model forecast lower rival finish probability on eight paired futures. Zero bought another turn. It forecast a higher focal finish probability on four. Zero changed the eventual focal winner. The one new focal win came on peer board 811210000, under the first fresh suffix. The model forecast zero wins for any seat whether v8 accepted brick for wood or refused. On that suffix v8's refusal converted a rival win on turn 73 into a focal win on turn 78. The original chance tape gave the same rival the win on turn 57 either way. One favorable repeat on a selected root carries less weight than the 96 natural board outcomes and illustrates why a favorable observed line is insufficient to promote a decision. [Fresh paired continuations](screen-suffixes.json) · [Predictions compared with realized futures](screen-suffix-score.json)

## Reproduction

Use the project's existing Python environment from the repository root. The checked-in freeze binds the exact actor, arena, schedule, branch runner, stock sources, specialist identities and project lockfile. These commands replay the original screen, rescore its output, inspect actual branch timing, replay additional suffixes, and compare forecast and outcome changes.

```sh
export PYTHONPATH=src:.
export PYTHONDONTWRITEBYTECODE=1
lane=docs/experiments/v8-strategic-continuations/endgame
.venv/bin/python "$lane/study.py" run --stage screen --workers 2
.venv/bin/python "$lane/study.py" score --stage screen
.venv/bin/python "$lane/check.py" --stage screen
.venv/bin/python "$lane/study.py" forks --stage screen --workers 2
.venv/bin/python "$lane/suffix_score.py" --stage screen
```

The deterministic study uses one independent physical board per focal seat and field assignment. It bootstraps paired board outcomes within the eight field-and-seat strata. The descriptive alternate-future cases share the realized initial game state and development deck. Dice and robber steals after the root use fresh suffix keys. Such futures from the same board are correlated.

For slower machines, `fast_panel.py run --stage screen --workers 2 --cache /path/to/checkpoints` observes both candidate menus on the same stock trajectory and skips a redundant game only if the entire trajectory has no disagreement. It resumes with complete board records saved in the chosen checkpoint directory. Its `verify` mode, with the same cache argument, compares both full arm records and the stock trace against the original runner on an off-panel board.
