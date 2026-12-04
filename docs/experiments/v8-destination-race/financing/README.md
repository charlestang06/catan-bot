# How rival settlements were funded

On the 64 held-out simulator boards there were 20 distinct rival settlements that took or closed nominated sites within eight table turns, spanning 16 boards. Seventeen of those rivals exchanged resources on the turn they settled. The native action recorder reproduced each original full-game hash. [Actions for each closing seat](receipts.json) · [Coverage](summary.json)

Board 811371030 shows how a reachable neighbor can be correctly identified and still underpriced. On turn 69, vertex 42 was the nominated site. The chance of executing the sequence was underestimated. [Forecast heat map by seat and vertex](../forecast/blockers.json) · [Executed purchases](receipts.json)

To test whether domestic trades actually mattered, we replayed all nine qualifying rival claims across seven boards. At the first originally accepted domestic offer involving the settling rival on its closing turn, the recipient rejected that one offer. Some deals involved only rivals; the focal player could not unilaterally reject them in a live game. [Matched original and one-rejection continuations](trade-forks.json)

Only four of nine rival claims still occurred for that rival within the original eight-turn window. Two still occurred at the same place and time. After a rejection, four sites were still open at the deadline and one went to the focal player instead. For example, seat 0 took site 5 on board 811371020 by trading with seat 3 and settling on turn 26. When seat 3 refused, focal seat 2 settled there on 28, though seat 0 eventually won both games. The nine selected continuations yielded two focal wins in each arm, with one gain and one loss. [Branch counts](trade-summary.json)
