# When championship players can finish

Across 105 Champs Season 35 Division 1 games, **31 winners started their final turn with only five or six visible points**. Another 25 started at seven. The first player to reach seven visible points ultimately won 41 games. Those figures use the last named award holder. Allowing an unrecorded neutral Longest Road gives 56–68 winners starting their last turn at seven or below. At least 35 winners trailed the visible leader, rising to 47 under the named-holder convention. [Game-level results](games.jsonl.gz) · [Event source](../../tournament-replays-2026-12-02/report/elite-analysis/README.md)

On first reaching five visible points, 88 of 105 eventual winners built a settlement or city without holding an award. On first reaching seven, 36 crossed by receiving Longest Road, 21 by receiving Largest Army, 15 by building while already holding an award and 33 by building with neither award. Among **all 274 seats** that reached seven, the same counts were 82, 37, 64 and 91. The 105-game sample includes 67 Longest Road changes between named holders and 17 Largest Army changes. On the actual winning turn, 26 winners received Longest Road, nine received Largest Army and one received both. These are observed routes, with selection for players who reached the threshold. They do not identify the return to buying a card or building a road when alternatives were available. [Count tables and example events](summary.json)

## Reading an opponent's unplayed cards

At the start of each normal turn, before the roll or any pre-roll action, predict whether the active player wins that turn. All 105 games were held out in turn. The two models use the opponent-visible score and, for the second model, the public count of the active player's unplayed development cards. Neither the identity of a card nor the number of turns remaining enters the prediction. [Benchmark specification](METHOD.md)

| Turn starts | Winning turns | Brier, score only | Brier, score + card count | Log loss, score only | Log loss, score + card count |
| --- | ---: | ---: | ---: | ---: | ---: |
| All 6,977 | 105 | 0.01341 | 0.01280 | 0.05298 | 0.04718 |
| 2,157 at five or more visible points | 105 | 0.04336 | 0.04142 | 0.17067 | 0.15257 |

Lower values mean better forecasting. On starts at five or more, the Brier difference was −0.00195 with a 95% paired whole-game bootstrap interval of −0.00294 to −0.00096. The interval resamples games' fixed held-out predictions within one division and season. It excludes variability due to refitting or playing different fields. At game end 79 winners had at least one point beyond their public score. All 420 final scores were compatible with each seat's unplayed-card count and the standard deck's five hidden VP cards. The terminal residuals are available for evaluation only. [Scores and reproducible method](summary.json)

## Two winning turns

- **Five visible points, four unplayed cards.** Seat 2 trailed seat 4 by three. The winning turn's events 422–431 record a roll, Monopoly, two bank exchanges interleaved with three roads, a development purchase before the last road, and the Longest Road award from seat 4. Seat 2 reached seven visible and finished with ten. Final scores in seat order were **6, 10, 7, 6**. The resource selected for Monopoly and the identity of the purchased card are unavailable. A planner can search for a reachable road award with a whole-turn resource budget, updating after each exchange and purchase. [Tournament replay](https://twosheep.io/replay/-Nrh7A9kxQSt88rq1DCn)
- **An accepted trade joined two scoring routes.** Seat 1 started at six visible with Largest Army. Seat 3, at seven visible, gave one brick and two wheat for one ore. Seat 1 built a city, played Year of Plenty for wood and brick, built two roads and received Longest Road. Events 389–399 end with nine visible and **10, 7, 7, 5** in seat order. The observed trade is a test case for estimating what the proposing player can finish after receiving the basket. The replay has no declined-trade counterfactual. [Tournament replay](https://twosheep.io/replay/-Nrg5w_CLC55Jqn-CeoZ)

## What to test in the agent

1. Estimate each opponent's chance to finish on their next turn using their public VP, held-card count and award proximity. Start at five visible points. In simulation, measure calibration and whether acting on the estimate improves wins through trade responses or robber targeting.
2. From states where an award, city or settlement might complete a victory, search short sequences using the exact legal roads, playable cards, candidate trade and remaining pieces. Compare against the existing planner on the same frozen states and seat-rotated games. Measure wins and opponents who finish before the plan converts. A successful visible sequence is also worth testing as a defensive threat.

The event archive has setup geometry and later action names. Post-setup road coordinates, legal alternatives and declined offers are unavailable. Every recorded army award followed that actor's Knight and every road award followed their road or settlement build. The archive permits named-holder tracking and a conservative sensitivity check for road neutralization after an opponent settlement. No terminal neutral alternative survived the hidden-card bounds. A simulator with full public board geometry can calculate award ownership and contest distances directly. [Method](METHOD.md) · [Replay audit](audit.py)

Run `.venv/bin/python docs/experiments/v8-mid-late-priorities/championship/audit.py verify` from the repository root to reproduce the aggregate and all 105 per-game records. Use `run` to regenerate both artifacts.
