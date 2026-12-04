# When the human built four roads, what did v8 do after the Knight?

On turn 71 of league game `s2-league1-game1`, the human paid for four roads to take Longest Road. Stock v8 preferred a Knight as its first move. We gave four players the same recorded public position, using eight separately sampled sets of legal rival hands and development decks. Stock v8 played all opponents. The four focal alternatives shared the same sampled hands, deck, dice and indexed steals within each world. Each forced road sequence handed control back to stock immediately after its fourth paid edge. [Recorded human moves](../claim/mechanics.json) · [Sampling and interventions](PROTOCOL.md)

| Focal turn-71 decision | Reached ten on turn 71 | Held Longest Road at the end of turn 71 | Eventually won |
| --- | ---: | ---: | ---: |
| Stock v8, Knight first | 6/8 | 6/8 | 8/8 |
| New three-/four-road rule allowed to act that turn | 6/8 | 6/8 | 8/8 |
| First four recorded human edges, 4→5→0→10 | 3/8 | 8/8 | 8/8 |
| Four proven edges, 1→0→4→5 | 6/8 | 8/8 | 8/8 |

The new multi-road player preserved stock's first move and matched every later move in all eight games. In five of the six immediate stock wins, v8 played the Knight, moved the robber, built road 1 and settlement 1, then paid for roads 0, 4 and 5 to take the award at ten. That sequence spent five wood, from a starting hand of four. The intervening steal supplied the fifth wood; there was no trade or additional roll. In the sixth immediate win, a development purchase took v8 to eight points before four roads supplied the last two. The human's route got the award in all eight worlds, and the Knight-first route combined the settlement and the award in five. These eight simulated worlds are **one historical decision**, with opponents modeled as v8. They do not identify the winner of a counterfactual game against the recorded humans. [All actions, winners and paired world IDs](results.json)

The public sampler originally initialized the simulator's default coastline and rejected all eight worlds before play. We used the archived STAC board constructor to install the public league coastline, verified exact equality of the board, ports, acting hand, public players and ordered legal menu, and then applied the same sampling rules and seeds. The earlier rejected worlds have no game outcomes. [Original reconstruction check](default-map.json) · [Reproducible implementation](study.py)
