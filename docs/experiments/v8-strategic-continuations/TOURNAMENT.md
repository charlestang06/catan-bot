# What precedes a tournament scoring move?

In 105 Season 35 Division 1 championship games, 98 winners had a publicly recorded scoring move on their last turn. Sixty-two of the 105 made a bank or port trade before their last public scoring move. Fifty-three played a development card before it. One completed a domestic trade before it. Bank exchanges and card plays frequently occurred on the same turn. A development-card purchase that produced a hidden victory point cannot be identified as such from the purchase event. [Original replay archive](../tournament-replays-2026-12-02/RESULT.md) · [Counts](tournament-turns.json)

| Observed action before the active player's last public scoring event | 105 winning turns | 2,052 other turns starting on five or more visible points |
| --- | ---: | ---: |
| The turn contained a public scoring event | 98 | 573 |
| Bank or port trade | 62 | 301 |
| Completed domestic trade involving the active player | 1 | 115 |
| Played a development card | 53 | 171 |
| At least one of those three actions | 83 | 431 |
| Turn contained at least two public scoring events | 30 | 33 |

Count a city upgrade, settlement or new award for the active player as a public scoring event. A Knight play immediately followed by Largest Army counts as a card preceding the score. The last row counts scoring events, independent of which action preceded them. A settlement that triggers an award can produce two recorded events. All 105 winning turns started on at least five visible points under the last-named-holder convention. The source records completed deals and omits rejected offers. A move that appeared earlier in a successful turn may have been incidental. These counts cannot establish that a trade caused a win or that a rejected offer would have helped an opponent.

This motivated testing an offensive rule that selects a legal Year of Plenty pair only if the resulting cards, current ports and pieces can complete a public route to ten on the same turn. The separately tested endgame defense model looks at all four seats when considering a robber move or domestic offer. A cashable bank exchange is one reason a rival's actual turn can go beyond that model's projection. In the one observed domestic-trade example, the eventual winner received brick and wheat for ore, built a city, played Year of Plenty and took Longest Road. [Direct championship replay](https://twosheep.io/replay/-Nrg5w_CLC55Jqn-CeoZ) · [Card and port experiment](plenty/PROTOCOL.md)

Run `.venv/bin/python docs/experiments/v8-strategic-continuations/tournament.py check` from the repository root to reconstruct the counts. [Recount script](tournament.py)
