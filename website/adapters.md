# Environment adapters

An **adapter** translates between the place a game is played and the data the bot needs. It maps board locations, cards, and legal moves into a [shared player view](reference.rst). After the bot chooses, the adapter sends the choice back in the host's own format. The game engine owns the board and applies the rules.

The [turn guide](architecture.md) shows the common decision loop. This page explains which parts change with the host.

## JSettlers Practice

The browser and the bot connect separately to the same local JSettlers game. The browser displays the human seat's state. A Java client receives each robot seat's state and asks a persistent Python worker for its move.

```{mermaid}
flowchart LR
    Browser["Browser player"] <-->|"Player view and choices"| Game["JSettlers referee"]
    Game <-->|"Robot seat events and native moves"| Java["Java robot client"]
    Java <-->|"Shared observation and chosen action"| Python["Python bot policy"]
```

The bridge maps native board locations and seat numbers to shared IDs. After Python picks a move or offer, Java submits it to JSettlers. Once the action applies, the next decision uses the updated hand and board.

| Where the offer is made | When the cards move |
| --- | --- |
| Browser player in standard Practice | An acceptance registers interest. The proposer confirms a seat, then the engine checks the current offer and cards. |
| Standard JSettlers robot | The engine can settle immediately on the first legal acceptance. |
| Any seat in tabletop Practice | Invited sellers accept, decline or counter. The proposer picks a seller and price. The referee checks both hands and settles that exact exchange. |
| Production simulator | The configured market can collect replies and let the proposer choose a partner. Check the study manifest for the exact rules. |

Withdrawing an offer clears its pending replies. Standard JSettlers Practice has an unlimited bank. The four-player tabletop referee starts with 19 cards of each resource, reports the remaining stock to each seat, and allows another proposal after each market closes. [Browser trade walkthrough](jsettlers-walkthrough.md#from-an-offer-to-a-build) · [V12's Practice and simulator trade rules](v12.md#multiple-deals-and-counteroffers)

## Simulator and Lanzenbrecher

The Python simulator builds observations and applies moves directly. It can also run a separate **worker**, a process that keeps its own game copy in sync and returns decisions. The Lanzenbrecher adapter uses the Open Seat protocol to exchange game events and choices with that worker. The worker can receive extra state to maintain its copy. When fair search is enabled, it searches from the evidence available to its player and samples possible hidden hands. [See how Compact256 searches for moves.](v12.md)

{repo}`Open Seat integration <integrations/lanzenbrecher/README.md>` · {repo}`Simulator report <docs/simulator-report.md>`

## Colonist

The Colonist browser adapters handle browser transport and verified action execution. A session needs a reader that can verify the player's view and the result of each action. See the {repo}`browser integration guide <docs/browser.md>` and {repo}`staged action design <docs/colonist-staged-execution.md>`.

## Physical-board photos

The physical adapter reads a photo and its verified annotation. The annotation supplies game information the image alone cannot establish, such as the acting player's private cards and legal moves. See the {repo}`capture format and reader guide <docs/perception.md>`.

## Follow the integration code

| If you are working on… | Start with |
| --- | --- |
| A robot move in Practice | {repo}`Java client <integrations/jsettlers/java/colonist/jsettlers/PlannerClient.java>` and {repo}`Python decision worker <src/colonist_rl/adapters/jsettlers.py::_Session.choose>` |
| A browser move or payment | {repo}`Browser seat <integrations/jsettlers/web/java/soc/web/WebSeat.java>` and {repo}`offer confirmation <integrations/jsettlers/web/java/soc/web/TradeConfirmation.java>` |
| A native simulator opponent | {repo}`Lanzenbrecher adapter <src/colonist_rl/adapters/lanzenbrecher.py>` |
| A verified capture | {repo}`Capture records <src/colonist_rl/adapters/capture.py>` and {repo}`photo adapter <src/colonist_rl/adapters/physical/__init__.py::PhysicalBoardAdapter>` |

The {repo}`full adapter reference <docs/adapters.md>` describes compatibility imports, host behavior, and capture examples.

## Future work

The {repo}`adapter research notes <docs/adapters.md#future-work>` cover the remaining integration work. To verify a change, start with the [tests that match your component](repository.md#verify-a-local-change).
