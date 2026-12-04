# What human players bought when a city and a new settlement were both available

In twelve recorded four-player STAC league games, the acting player could fund either a city or one paid road followed by a newly connected settlement on **11 separate turns across eight boards**. The first building they bought was an available city seven times, the exact road and settlement once, and a settlement already connected at the decision once. On two turns they bought neither type of building. All eleven comparisons offered the same one immediate victory point from either purchase. [Exact menus, hands, port exchanges and observed moves](decisions.json) · [Native corpus and historical split](../../../../datasets/stac-decisions-v1/README.md)

| Native league cohort | Rolled economic decisions | Qualifying decisions | Distinct qualifying turns | Boards with a choice | City | Road then exact site | Already connected settlement | Neither |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development, 5 boards | 697 | 6 | 6 | 5 | 5 | 1 | 0 | 0 |
| Historical holdout, 7 boards | 900 | 7 | 5 | 3 | 2 | 0 | 1 | 2 |

Three turns illustrate why this choice needs more than a site score.

- In development game `s2-league5-game1`, seat 1 on turn 59 could upgrade four different cities by making two maritime exchanges. Instead the human spent existing cards on road 60 and settlement 46, in succession, then bought a development card. Settling 46 added seven unblocked production pips. Upgrading 24 could have added eleven. A pip here is one outcome among the 36 combinations of two dice. [Pre-action forecast and actual purchases](decisions.json)
- In held-out `s1-league2-game2`, seat 1 on turn 43 could buy road 7 and settle vertex 7 after two exchanges. An exchange and a city at 9 added thirteen production pips, compared with four at the settlement. The human exchanged and upgraded 9. [Turn 43 purchases](decisions.json)
- In held-out `s2-league1-game1`, seat 1 began turn 71 with seven points and four wood, five brick, four sheep, two wheat and no ore. Road 1 and settlement 1 were directly affordable. City 4 needed three port or bank exchanges. The player bought four roads, edges 4, 5, 0 and 10, and overtook a rival’s six-edge trail. With nine points the player traded four sheep for wood and bought road 6, taking the trail to eight. All five roads cost their normal price. A fresh v8 policy at the original decision played a Knight. That describes its first action only. [Actor view, legal alternatives and all five road actions](decisions.json)

## Human road geometry

Across 239 verified human paid road actions, 21 acquired Longest Road and 20 were made while already holding it. For each actual road and its legal alternatives with the same immediate trail length, we counted the distinct edges where one further road could immediately increase that trail. Fifteen of the 21 acquisitions offered multiple equal-length roads. Twelve of those fifteen differed on the number of future extensions, and the human chose a maximum in six of the twelve, including ties. Among the 20 roads played as holder, fifteen offered multiple equal-length roads, twelve differed in extensions and eight human choices maximized that count. The count measures geometry at that turn, before later rolls, rival construction or spending. A later road also needs cards and pieces. [Every edge and observed award change](decisions.json)

For example, seat 2 in held-out `s1-league2-game2` could reach a trail of five with edges 37, 38 or 67 on turn 28. They left three, one and four extending edges, respectively. The human chose 67, then settled its earlier model's projected vertex 50 on turn 40. The award had already changed hands on turn 34. [Native road comparison](decisions.json) · [Exact site audit from the preceding study](../../v8-tactical-decisions/roads/human-roads.json)

## How championship players responded to a lost road

In **105 TwoSheep Season 35 Division 1 games**, 103 had an announced Longest Road claimant. The first announced claimant won 27 of those games and the last announced claimant won 51. In 44 games, the replay announced a change from one seat to another at least once. There were 67 such changes. Sixty-six followed a road and one followed a settlement. The prior claimant eventually regained the award in 22 of the 67 cases. [Championship events and checksums](../../tournament-replays-2026-12-02/RESULT.md) · [Turn-by-turn transfers](decisions.json)

After 47 of the 67 changes, the displaced player had another turn before the game ended. On that first response turn, 23 built at least one road, 14 reclaimed Longest Road, five built a city and five built a settlement. These actions can overlap. Across the 67 transfers the new claimant won the game in 38, the prior claimant in 14, and a third seat in 15. A game with several changes contributes several transfers. A rival settlement can leave the award temporarily unheld without a separate announcement, so these are successive *announced* claims. The public championship log gives the build type and seat but omits the later road coordinates and the acting hand needed to certify all alternatives. [Per-game participants, response turns and final winner](decisions.json)

In championship game `-NpooXLPdnnkB3DnOTD3`, seat 1 took the award on turn 57. Seat 3 immediately regained it on turn 59 by building two roads. Seat 1’s next turn, 61, included a Knight and a settlement. Seat 1 reclaimed the award on turn 65 and won. In `-NplKRxD_JeajiKo7I-h`, seat 3 regained it on turn 55 after building three roads. Seat 2 won the game on turn 62. [Public championship action sequences](decisions.json)

## Scope and reproduction

The league scan joins each frozen actor observation to its unique label. A comparison requires a normal rolled turn, a city piece, a settlement piece and a road piece. Both lines must be payable from the same starting hand and certify a legal first action in the native menu. The connector must open the exact site, the money for required exchanges must be available at the actor’s ports, and the known bank supply must support each withdrawal. Current-turn projections check the distance rule, road connectivity, piece counts, early game termination and resulting points. The scan excludes domestic offers, future rolls, development-card effects and potential bank stock beyond the public lower bound. A game can contain other affordable lines outside these criteria. [Enumeration and scoring](study.py)

We retain the first qualifying decision per seat and turn, then label the actual subsequent purchases within that turn. The archive groups 12 distinct boards by its existing five-game development and seven-game historical holdout split. All 11 eligible turns and all 41 award-related roads occurred after a previously ambiguous private outcome in the source reconstruction. The stricter, completely unambiguous prefix therefore offers no cases here. The normalized snapshots still supply only the acting player’s information to the projection. Directly adjacent post-action snapshots verify the holder and new trail length on 39 of the 41 award-related moves. The results characterize observed choices and their public consequences. They cannot identify the outcome of a purchase that a human passed up. [Source normalization and private-information limits](../../../../datasets/stac-decisions-v1/README.md) · [Championship event decoder](championship.py)

From the repository root with the experiment’s pinned stock checkout, run either command. The script checks each source partition’s published digests, the championship extract digest, and ordered source IDs. The result also records hashes of the gameplay source modules.

```sh
PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-road-continuations/humans/study.py run
PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-road-continuations/humans/study.py check
```

The historical STAC-derived cases retain the corpus’s CC BY-NC-SA 4.0 terms. [Attribution and license](../../../../datasets/stac-decisions-v1/README.md)
