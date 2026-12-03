# Championship forecast at a live offer

All eight public history counts matched an independent action-based tally at **1,781 of 1,781** normal post-roll decisions on eight completed four-player games. This included all 567 first proposal opportunities and 1,624 observations whose event history had reached its 64-row cap. The live inference code also reproduced the archived probabilities for every one of the 950 development exchanges across 70 championship boards, to within 2.3 × 10⁻¹⁶ in each probability. [Audit receipt](feature-audit.json) · [Frozen model and feature order](../trade-scorer-replay/tournament-spending/parameters.json)

| Championship field | Native player-visible source at the proposal |
| --- | --- |
| Active player's own rolls | Count earlier public dice results by the player, including the current roll. |
| Roads built since setup | Count this player's roads on the public board, subtracting the two starting roads. This includes Road Building card placements. |
| Current settlements and cities | Count the active player's level-one and level-two buildings on the current board. A city upgrade removes one settlement. |
| Development purchases | Count the player's public purchases over the game. Card identities and awards provide no inputs. |
| Cards received from production or grants on the current turn | Count cards awarded by the roll and Year of Plenty. Exclude setup grants, thefts, Monopoly, domestic exchanges and bank trades. The championship public receipt rows after setup came from rolls or Year of Plenty. |
| Earlier builds and purchases this turn | Count this player's completed roads, settlements, cities and development purchases since the last end-turn event. Include free roads. |
| Earlier exchanges this turn | Count completed domestic and maritime exchanges once each, even if the visible event contains separate rows for each side. The currently proposed trade has not executed. A rejected proposal contributes zero. |

The price features use the cards the active player would give and receive. The player’s decision to send a particular price and the other seat’s possible response are handled separately. The model produces five unconstrained probabilities in the order road, settlement, city, development purchase and turn end before any further build. The training definition includes the first subsequent build even when other exchanges intervene. [Training definitions](../trade-scorer-replay/tournament-spending/protocol.json)

The native adapter streams the focal player's own observations beginning in setup. Turn-level counters reset at a public end turn. Cumulative purchases count the action, regardless of the drawn card. Events emitted at the same decision version are processed together, including a public roll total and its production payouts. Observing the same view twice is safe. A tracker seeing only a late 64-row suffix, or missing the overlap needed to certify the earlier prefix, returns an unavailable history. At that position the history scorer can use the separately fitted terms-only forecast. The driver records prefix availability. Native serialized decision data can warm the tracker by sorting the actor’s ordinary views chronologically and associating each reconstructed prefix with its decision version. [Runtime implementation](forecast.py)

The eight validation games used seeds 1989726100 through 1989726107 and seeded heuristic players. They completed 145 domestic trades, 113 maritime trades, 421 refusals, 30 free road placements and nine Year of Plenty plays. The independent tally consumes actual chosen action kinds, negotiation outcomes and the active seat's own card count change on a roll or Year of Plenty. It observes neither other hands nor the hidden development deck. The comparison also checked upgrade accounting on the public board. In the five STAC development games, all 329 first windows yielded a complete streamed prefix. The coverage check includes 699 normal actor frames across those games, including end-of-prefix frames with no usable next-action label. [Independent audit](audit_forecast.py) · [Boundary and orientation tests](test_forecast.py)

Use the project's Python environment with the [frozen v5 source extracted](../trade-scorer-replay/REPRODUCE.md). From the repository root, run:

```sh
study=docs/experiments/trade-build-value
export PYTHONPATH="$PWD/runs/second-tournament-replay/policy/src:$PWD/$study"
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
.venv/bin/python "$study/test_forecast.py"
.venv/bin/python "$study/audit_forecast.py" --out runs/build-value-feature-audit.json
cmp "$study/feature-audit.json" runs/build-value-feature-audit.json
```
