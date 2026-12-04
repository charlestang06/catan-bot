# Do the frozen rival forecasts transfer to human league games?

On seven STAC holdout games, the model with scoring routes had the lowest average four-class log loss and the lowest Brier error for any rival winning. Against the points-and-cards model, its log loss improved on five of seven games. On the five development games the route model's Brier error was slightly higher than the points-and-cards model's, and two fixed comparators had lower log loss. These are forecasts of historical human actions and outcomes. No agent played a human in this study. [Per-game results and counts](human-transfer.json)

| Frozen forecast | Development log loss | Development Brier | Development top-rival credit / 9 | Holdout log loss | Holdout Brier | Holdout top-rival credit / 18 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Visible points and unplayed cards | 0.06365 | 0.01550 | 9 | 0.12370 | 0.03291 | 13 |
| Add resources, production and seat order | 0.07424 | 0.01747 | 8 | 0.11570 | 0.03144 | 14 |
| Add scoring routes | 0.06274 | 0.01583 | 8 | 0.09496 | 0.02862 | 17 |
| Championship frequencies | 0.05809 | 0.01526 | 9 | 0.11886 | 0.03440 | 16 |
| Existing dice-and-geometry heuristic | 0.04554 | 0.01609 | 9 | 0.18182 | 0.04018 | 15 |

Log loss uses the three rivals in turn order and a fourth outcome in which the focal player reaches their next turn. Brier error scores the probability that any rival wins first. Both metrics average across the windows within a game, then give each game equal weight. Ranking credit divides ties evenly and is summed across positive windows. Highest visible score alone received 9/9 and 12.5/18. Three preceding player perspectives can share one eventual winner. The nine and 18 positive windows cover just three and six distinct finishes, respectively. Repeated players are also possible across boards. [Metric implementation](score.py)

## Absolute risk

The route model ranked the eventual winner well on the holdout. Its 78.5% estimate in the highest band exceeded the observed 3 wins in 9 windows. At six or fewer visible points it predicted 0.6% on average against 6 wins in 381 windows. These are descriptive window frequencies, with all overlapping perspectives counted. Development observed all its positive windows in the highest band. [Calibration for all five forecasts](human-transfer.json)

| Highest visible rival points | Development rival wins / windows | Route mean risk | Holdout rival wins / windows | Route mean risk |
| --- | ---: | ---: | ---: | ---: |
| ≤6 | 0/250 | 0.3% | 6/381 | 0.6% |
| 7 | 0/32 | 6.0% | 5/30 | 12.3% |
| 8 | 0/23 | 14.8% | 4/10 | 33.0% |
| ≥9 | 9/21 | 37.7% | 3/9 | 78.5% |

## Source coverage and labels

Twelve four-player games have **793** normal source end-turns. We could score **756** verified native observations covering all 48 seat-game combinations, with a known outcome for every scored window. The two truncated development replay prefixes omit 22 and four source end-turns. The truncated holdout prefix omits eleven. The omitted 37 end-turns include all three perspectives on each of those three games' finishes. Their earlier recorded end-turns remain usable. [Development manifest](../../../../datasets/stac-decisions-v1/development/manifest.json) · [Holdout manifest](../../../../datasets/stac-decisions-v1/holdout/manifest.json)

| STAC game | Split | Source ends | Scored ends by native seat 0–3 | Winner in native seating | Scored positive windows |
| --- | --- | ---: | --- | ---: | ---: |
| s2-league5-game1 | Development | 55 | 14, 14, 14, 13 | 3 | 3 |
| s2-league5-game2 | Development | 66 | 17, 17, 16, 16 | 2 | 3 |
| s2-league5-game3 | Development | 79 | 15, 14, 14, 14 | 3 | 0 |
| s2-league5-game4 | Development | 79 | 20, 20, 20, 19 | 3 | 3 |
| s2-league5-game5 | Development | 73 | 18, 17, 17, 17 | 1 | 0 |
| s1-league2-game2 | Holdout | 44 | 11, 11, 11, 11 | 0 | 3 |
| s1-league3-game3 | Holdout | 83 | 21, 21, 21, 20 | 3 | 3 |
| s2-league1-game1 | Holdout | 77 | 20, 19, 19, 19 | 1 | 3 |
| s2-league3-game1 | Holdout | 55 | 11, 11, 11, 11 | 3 | 0 |
| s2-league3-game5 | Holdout | 47 | 12, 12, 12, 11 | 3 | 3 |
| s2-leagueM-game2 | Holdout | 67 | 17, 17, 17, 16 | 3 | 3 |
| s2-leagueM-game3 | Holdout | 68 | 17, 17, 17, 17 | 0 | 3 |

Features come from the acting seat's native observation immediately before the human chose a legal post-roll end-turn. We verified the SQL before-state ID and acting seat for each row. Two merged records include a separately wire-confirmed, victimless robber move before ending. The exporter verifies the acting hand and own development cards against the source. Twenty-two scored views precede the first ambiguous private event in their game's native reconstruction. The other 734 use source-verified acting-seat inventories after such an event. The forecast removes the bank and inferred opponent-hand ledgers. It uses the original feature extractor, including the fixed dice paths, and only information available to that player. [Decision corpus and provenance](../../../../datasets/stac-decisions-v1/README.md) · [Feature extractor](capture.py)

Outcomes come separately from the complete SQL action trajectory, including games where native replay stops early. All twelve sources have one final win marker, a terminal state and a final turn owner consistent with the seat rotation. We map seats by the game's native starting-seat offset. With three further completed rival turns, the focal player has returned and the outcome is zero. With fewer than three, the win fell inside the window and the label identifies that rival. The winning turn itself has no ordinary end-turn view. [Public gameplay export](../../../../datasets/stac-gameplay-v1/README.md)

The three learned models read the saved simulator coefficient vectors and centering and scaling values. The championship comparator reads the fixed ten-by-four probability table from the original 105-game estimator. The transfer evaluation fits no parameters. No STAC data enter training, smoothing, feature selection or tuning. The STAC split predates this audit. Run `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-strategic-continuations/forecast/human_transfer.py check` from the repository root to reproduce the results. [Frozen simulator models](results.json) · [Transfer script](human_transfer.py) · [STAC data terms](../../../../datasets/stac-decisions-v1/STAC-LICENSE.txt)
