# Who reached the site in human play?

In the seven held-out STAC league games, 94 paid roads shortened a path to a previously unsampled open settlement site for the acting seat. Within the road turn and seven later table turns, the focal player acquired the nominated site 13 times, built next door twice, and saw a rival take it or close it five times. The player’s intended destination is unknown. [Selection and observation window](PROTOCOL.md) · [Public decisions and outcomes](decisions.jsonl.gz)

All five rival closures fell among the 12 road positions scored at least 10% rival risk. None of the 82 below 10% were closed by a rival within the window. On turn 10 of held-out game `s2-league1-game1`, seat 0 built roads 70 and 71. A second example from `s2-leagueM-game2` has seat 1 building road 43 toward 33 on turn 23. The forecast had assigned about 56% to that exact seat closing via a neighbor. [Held-out choices](decisions.jsonl.gz)

| Held-out cohort | Decisions | Own exact | Own adjacent | Rival exact | Rival adjacent | Open or game ended | Rival-first Brier, model / human development rate / v8 geometric risk |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| After a paid human road | 94 | 13 | 2 | 3 | 2 | 74 | .0277 / .0536 / .1199 |
| When an exact settlement and another spend were legal | 46 | 35 | 2 | 0 | 0 | 9 | .0025 / .0045 / .1164 |

The 46 spending observations nominate the best production site the player could settle immediately. They show how often humans secured those sites in ordinary play. Only four of the 94 held-out road decisions and none of the 46 spending decisions predate the archive’s first ambiguous private event on their game. Five road windows and three spending windows across the two partitions were censored by the end of a partial record. [Replay limitations](../../../../datasets/stac-decisions-v1/README.md) · [Counts and calibration bins](summary.json)

The nine-outcome Brier score after a human road improved from .381 with a smoothed prior from five development games to .324 with the structural model. Its log loss was worse, 1.048 against .856, with a probability floor of 1e−8 for scoring. Rare events the model considered nearly impossible are expensive under log loss. The whole-game 95% interval for the Brier change was −.108 to +.003. The seven boards and repeated decisions limit the precision of the comparison. [Scores by cohort and split](summary.json)

The larger TwoSheep championship archive records purchases on 105 boards. Of 1,556 post-setup turns with at least one road, the same player bought a settlement after the first road on 287. Among 1,468 such turns with three more logged rival turns, at least one rival bought a settlement somewhere on the board in 523. The archive lacks reliable midgame settlement coordinates. Only the league data above identify whether the rival actually closed a nominated site. [Championship event counts](summary.json) · [Underlying championship records](../../tournament-replays-2026-12-02/RESULT.md)
