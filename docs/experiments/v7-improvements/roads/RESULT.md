# When a road becomes a settlement

The original screen gave 23 v7 roads a mean 99.46% chance of reaching their named settlement. V7 reached 19, with a median delay of four own turns. Of the four misses, three harbors remained open and connected when a rival won. On the fourth, v7 eventually settled next door. No opponent blocked the named site in these 23 games. All 23 root observations, historical action prefixes, terminal action traces, scores, winners, and settlement delays reproduced exactly. [Original 240-board confirmation](../../v7-parallel-studies/expansion/confirmation.json) · [Archived replay evidence](archive.jsonl.gz)

## What v7 did on the board

| Board | Site | Observed sequence |
| --- | ---: | --- |
| 927592042 | 14 | A rival was one road from a potential denial. V7 bought road 15, upgraded vertex 22 on its next turn, completed road 16 on its second, and settled 14 on its third. Site 14 added seven ore pips and one sheep pip. V7 won 10–9. |
| 927592032 | 23 | V7 bought road 27 to a ten-pip intersection, switched to site 46 and settled it, then returned to 23 and settled on its seventh following turn. V7 won with ten. A switch recorded midgame can leave a valuable option open. |
| 927592018 | 38 | V7 paid for both named edges, 51 and 50. It also bought a city and a development card. The generic harbor was still connected when a rival won 21 table turns after the first road. |
| 927592104 | 29 | V7 connected the sheep harbor with edge 37, then upgraded a city and bought three more roads. The harbor was still connected when a rival won 23 table turns after road 37. |
| 927592120 | 53 | V7 connected a wood harbor while owning 15 wood production pips, its highest resource. It then built two further roads and bought a development card. A rival won 41 table turns after the first road, with the harbor still open. |
| 927592214 | 46 | After road 60, v7 switched to 35 on its next turn and settled there three turns later. It later bought road 59 toward vertex 45. Its own settlement at 45 excluded adjacent vertex 46 on its eleventh following turn. |

The three open harbors never appeared as legal settlement purchases after connection. On every such menu the public bank supply and the actor's existing trade ratios also ruled out paying for the site entirely with same-turn maritime exchanges. At site 38 the actor never had brick after the connector. On its third subsequent turn it exchanged four sheep for wheat, remained one brick short, and bought a development card. At site 29 it lacked sheep before upgrading a city. It lacked only wheat at two later decisions where it spent wood and brick on roads 39 and 40. At site 53 the hand lacked only wheat immediately after connecting and again four own turns later. V7 bought roads 71 and 30 on those turns. In contrast, settlement 46 was directly legal twice. V7 chose 35 on its fourth following turn and 45 on its eleventh. These are actual menus, including the costs of each selected purchase. [Every connected hand, legal window and exact action](archive.jsonl.gz) · [Case-by-case reconstruction](archive-summary.json)

The extra roads in those one-card-short hands had a measurable purpose. On board 927592104, road 38 **took Longest Road** by extending length four to five against a rival four. When the rival caught up at five, road 39 stretched the lead to six. When the rival caught up at six, road 40 made it seven. On 927592120, road 71 took Longest Road at five against four, and road 30 extended it to six against a rival five. On both boards the first award road was also part of a funded commitment. A one-turn saving rule that preserved these public award lines therefore reproduced both original action traces and scores exactly. The remaining decision to study is how often defending two points is worth delaying a connected harbor when the rival can match each extension. [Prespecified historical comparison](HARBOR-FORKS.md) · [Before and after lengths, hands and traces](harbor-forks.json)

A successful harbor illustrates the value of persistence. On board 927592080, v7 paid for road 20, upgraded a city and bought a development card, then paid for road 51. It took ten further own turns measured from road 20 to acquire generic harbor 39. It later made thirteen exchanges at a rate available only from that harbor and won 10–9–9–9. The first two traded three wheat and three wood, respectively, for ore. The actual exchange rates establish that the harbor was used; the replay cannot establish how many of those trades were necessary to win. [Public root and exchange history](archive.jsonl.gz)

Among the 19 successful sites, v7 bought an intervening city in 13 cases, a development card in eight and a different settlement in one. Five of the 23 original targets had a rival within one road of occupying or excluding the site. None had a rival already connected. Tournament game ending `kQu9` provides a reason to keep a harbor project available across turns. The player acquired the sheep port on their fourth turn and used the rate nine times in a 10–9 win. In `WSgU` two opponents closed the initial branches during setup. The eventual winner upgraded both starting settlements, then used the other road network to acquire a sheep harbor. Treat the observed actions as evidence about the value and timing of the options. The replay does not reveal the players’ private reasoning. [Sheep-harbor replay](https://twosheep.io/replay/-NqZljzUaXdlPB6EkQu9) · [Two-city recovery replay](https://twosheep.io/replay/-Nrm7BoVvcNpjphoWSgU)

## What generalizes to new boards

The eight-input forecast was fitted on 237 distinct paid-road destinations across 96 development games. The independent evaluation collected 238 destinations across 96 different games. The same release actor selected and completed every control action. Each panel rotated four seats against hybrid, v5 peer and mixed tables. Of the 238 held-out sites, 105 were acquired within two own turns, 192 within eleven and three later. Thirteen were taken by a rival and two were closed by a rival's adjacent settlement. V7 excluded one site itself. Twenty-seven remained open at the terminal position, including four for which v7 had switched its named plan. [Development cohort](development-summary.json) · [Held-out scores and strata](heldout-summary.json)

| Forecast | Within two own turns, Brier | Within eleven own turns, Brier |
| --- | ---: | ---: |
| Development-panel completion rate | .2481 | .1573 |
| Original economic model | .2640 | .1608 |
| Original economic model, recalibrated on development games | .2354 | .1452 |
| Frozen eight-input forecast | .2245 | .1312 |

Lower Brier scores indicate better probability forecasts. At eleven turns the eight-input forecast estimated 83.70% against 80.67% observed, compared with 92.28% from the original economic model. Paired resampling of whole boards put its Brier improvement over the economic model at .0060 to .0546 (95%). The interval versus the development base rate was .0067 to .0492. The interval versus recalibrating the original economic score was −.0005 to .0290. At two turns, its Brier improvement over the economic model was .0104 to .0684, although the overall estimate of 50.68% still exceeded the observed 44.12%. Among the 17 sites with a rival already connected to the target or a legal neighboring vertex, ten were acquired within eleven turns. The frozen estimates averaged 59.79%, compared with 39.52% for the economic model. This subgroup is small. [Paired intervals, log loss and per-stratum probabilities](heldout-summary.json) · [Frozen coefficients](model.json)

The package now exposes `forecast_settlement_arrival(view, road, *, site, route, previous_sites=())`. Pass the pre-purchase player observation, v7's chosen road and its exact named route. The result gives the chance of acquiring that vertex by the second and eleventh following own turns. It applies to one- or two-road routes on the standard four-player board with 2–6 own points and a public rival leader at 2–8. The observed risk includes the chance that the same planner later changes projects. Do not read it as the result of forcing a player to finish building there. For first-nomination tracking, keep a set per playing seat and game. Supply the sites previously nominated on a paid road, then record the current nomination after the query. Repeating a query with the same history gives the same answer. [Packaged public estimator](../../../../src/colonist_rl/planner/settlement_arrival.py) · [Scope and regression tests](../../../../tests/test_settlement_arrival.py)

Reconstructing all 96 held-out games verified both raw probabilities exactly at **238 of 238** nominations. The two independent fits gave three cases a higher chance at two turns than at eleven. The package enforces the order of these deadlines by replacing each crossed pair with its midpoint. This correction was added during packaging, after observing the frozen fits. Its final Brier scores were **.2242** at two turns and **.1309** at eleven. The original forecasts, intervals and all three pooled pairs remain available for inspection. [Package parity and corrected scores](package-parity.json)

The playable challenger could defer one risky road per game for a specific competing purchase or a one-card city reserve. Across all 96 full paired games, no road met every frozen condition. Twenty-eight destinations had a forecast of 65% or less. Only one destination in the full panel had an unprotected qualifying alternative, and its forecast was 87.1%. Both actors won 35 games, with identical four-player final scores on every board. These matches establish how rarely this rule fires in this panel. They provide no estimate of how well its alternatives would have worked on eligible cases. [Frozen action rule](INTERVENTION-PROTOCOL.md) · [Experimental player](candidate.py) · [All 96 paired results](intervention.json)

## Reproduction

Set up the historical checkout and Python interpreter using the [reproduction guide](../REPRODUCE.md). The `src` tree at `8a9f10fb` has the same Git object ID as the road protocol’s release `e57c8ffc`. Run the following from the study checkout. Each panel uses two workers.

```sh
export PYTHONPATH="$V7_RELEASE/src:$V7_RELEASE"
STUDY=docs/experiments/v7-improvements/roads
"$study_python" "$STUDY/collect.py" archive
"$study_python" "$STUDY/archive_report.py"
"$study_python" "$STUDY/collect.py" development
"$study_python" "$STUDY/forecast.py" fit
"$study_python" "$STUDY/collect.py" heldout
"$study_python" "$STUDY/forecast.py" score
"$study_python" "$STUDY/intervention.py"
"$study_python" "$STUDY/parity.py"
"$study_python" "$STUDY/harbor_forks.py"
```

The raw journals store global turn deltas, with four regular turns per focal own turn. Event targets use simulator vertex and edge IDs. A rival distance of four means no legal rival denial was found within three roads. Production pips are visible roll weights and exclude timing or robber effects. The income forecast uses the actual visible robber and the actor's hand. Only the post-game scorer reads terminal outcomes. [Frozen enrollment and analysis](PROTOCOL.md) · [Calibration control](CALIBRATION-CONTROL.md) · [Causal screen](INTERVENTION-PROTOCOL.md)
