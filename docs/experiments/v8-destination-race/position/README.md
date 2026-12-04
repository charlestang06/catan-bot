# Road 39, the remembered site and the rival’s card

On board 811361011, v8 had an open, connected site at 30. The proposed road 39 was the edge between 30 and 31. Settlement spacing meant that buying either site closed the other. Both award roads spent the focal player's last wood and brick, leaving one sheep. Stock took road 7. In the simulated alternative it paid for 39. On that branch seat 3 settled neighboring 32 two turns later. Both original full-game histories reproduced through their terminal actions. [Retained plan and board geometry](../roads/retained-site.json) · [Original branch results](summary.json)

Changing the focal planner’s memory had a larger effect on **its own** destination than changing the lineup. Both edge choices were forced on the same 12 public-compatible deals under four combinations of focal memory and opponent policy. The four old worlds reproduced the previous search; eight further worlds used independent seeds. With edge 39 and three fresh v8 rivals, a freshly initialized focal v8 settled at 31 in seven of twelve worlds by twenty table turns. The focal player with its live plan settled at 31 in zero and closed it itself from a neighbor in ten. Against the mixed lineup, the corresponding exact-site counts were six for fresh focal v8 and zero for the live player. Changing the modeled opponents also changed title retention. The live player kept Longest Road to the twenty-turn cutoff in 5/12 with three v8 rivals and 12/12 with the actual lineup. Each count is twelve draws from **one position**. [Four-factor combinations and commitments](worlds.jsonl.gz) · [Eight- and twenty-turn counts](summary.json)

No public-world simulation with road 39 reproduced the actual turn-45 rival closure, including all twelve with the mixed lineup and live focal memory. Only one of the twelve mixed-lineup worlds closed at 32 within eight turns. Public information at turn 43 placed seat 3's hand at four cards with zero wood and sheep and showed one unknown development card. Two of the twenty unseen development cards were Year of Plenty. At the real table a seven let seat 3 steal wood. After road 39 it used Year of Plenty for wood and sheep, paid for road 41, then settled at 32. After road 7 it took two sheep and could pay for road 41 alone. [Original public bounds, menus and native rival actions](../roads/rival-response.json)

We crossed the two roads and the two legal Year of Plenty choices on the original deal and dice, leaving all other decisions to the native players. The resource choice determined whether seat 3 settled 32 that turn after **either** road. Suppressing this closure alone did not rescue road 39's loss.

| Focal road | Seat 3’s Year of Plenty | Settled 32 on turn 45 | Winner and finishing turn |
| --- | --- | --- | --- |
| 7 | Two sheep, naturally chosen | No | Focal seat 1 on 95 |
| 7 | Wood and sheep | Yes | Seat 3 on 73 |
| 39 | Two sheep | No | Seat 3 on 85 |
| 39 | Wood and sheep, naturally chosen | Yes | Seat 3 on 77 |

The card faces and native actions in this controlled replay are postgame evidence. A live planner can use the public card count, remaining card mix, and geometry to assign a probability to a sudden claim. The other six chance continuations from the actual hidden position separately test explicitly committing to 31 after paying for 39. [Controlled card choices](card-choices.json) · [Alternative dice and destination commitments](../roads/anchor-futures.json)
