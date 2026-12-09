# Environment adapters

The engine-independent contracts in `catan_bot.contracts` and topology in
`catan_bot.board` define a common vocabulary for simulation, JSettlers Practice, Colonist, and
verified physical-board input.
Environment-specific code lives in `src/catan_bot/adapters/`:

| Module | Responsibility |
| --- | --- |
| `jsettlers` | Translate JSettlers geometry, visible state and the native move menu into an observation |
| `jsettlers_market` | Adapt the dynamic policy’s proposals, replies and trade receipts to Practice |
| `lanzenbrecher` | Seat an Open Seat worker in the production simulator |
| `observation_io` | Versioned observation JSON and visibility-filtered event exports |
| `calibration` | Affine board-lattice to image coordinates |
| `capture` | Capture metadata, reader protocol, verified image annotations |
| `errors` | Shared perception exception |
| `colonist.browser` | Optional Playwright transport and browser lifecycle |
| `colonist.execution` | Authorized UI actions and verified before/after transitions |
| `colonist.staged_execution` | Policy actions through verified click, drag, and confirmation stages |
| `colonist.rendered` | Visible observation and control reader for the local browser-game fixture |
| `colonist.review` | Evaluate a policy choice on a verified position from a completed Colonist game |
| `colonist.seat` | Run a policy seat over JSON Lines with a first-party game referee |
| `physical` | Local photo ingestion through a supplied reader |

New code can import these modules directly. Existing `catan_bot.perception`
and `catan_bot.browser` imports remain supported and refer to the same objects.
The legacy browser module also retains its launch-factory patch boundary.
Observation/capture format names and versions are unchanged.

## Colonist

Use [Colonist decision review](colonist-review.md) to run a policy on saved
player-visible evidence. The guide includes an annotated incoming trade from
the completed guest walkthrough.
Use the [referee worker](colonist-seat.md) when the game server can supply
player observations and apply actions to a live bot seat.

```python
from catan_bot.adapters.colonist.browser import PlaywrightSession
from catan_bot.adapters.colonist.execution import BrowserAdapter
```

Browser transport and execution still require the same explicit session setup,
verified reader, calibration, controls, and authorization described in
[browser integration](https://github.com/charlestang06/catan-bot/blob/main/docs/browser.md) and [capture handling](https://github.com/charlestang06/catan-bot/blob/main/docs/perception.md).
Importing the browser implementation does not launch Chromium or import
Playwright until a session is opened.

The [staged executor](colonist-staged-execution.md) drives the local browser
fixture. The [attached watcher](browser.md#official-play-vs-bots) uses the same
executor against three built-in Colonist bots.

## Physical-board photos

```python
import json
from pathlib import Path

from catan_bot.adapters.capture import AnnotatedCaptureReader
from catan_bot.adapters.physical import PhysicalBoardAdapter

annotation = json.loads(Path("board-annotation.json").read_text())
adapter = PhysicalBoardAdapter(reader=AnnotatedCaptureReader([annotation]))
capture = adapter.read_photo("board-photo.jpg")
observation = capture.observation
```

The annotation format is the existing `colonist-rl.capture` envelope documented
in [capture handling](https://github.com/charlestang06/catan-bot/blob/main/docs/perception.md). It binds complete, explicitly verified
player state to the exact photo bytes by SHA-256. An unknown image, invalid image,
unverified annotation, or missing required observation fields is rejected.

`PhysicalBoardAdapter` requires a reader. A future recognizer can implement
`CaptureReader.read(image_bytes) -> CaptureObservation`; the adapter preserves
its verification, stability, and confidence metadata and propagates its errors.
There is no automatic terrain/number recognizer or physical action executor.
Photos alone do not establish private resources, development cards, legal
actions, or decision context, and missing values are never filled with zeros.
Callers must establish that complete state before using it for decisions.

The physical/shared modules do not import Colonist browser execution, Playwright,
Torch, Catanatron, or the simulator. Shared affine calibration is useful for
verified planar captures; arbitrary perspective photos may require a separate
geometry model and reader.

## JSettlers Practice

The browser and planner use separate connections to the same local Practice
server. The web gateway exposes the human seat’s view and sends its choices to
JSettlers. The robot adapter gets its own seat view over JSettlers’ practice
transport. The engine owns legality, chance outcomes, payment and final scores.

```mermaid
flowchart LR
    UI["JSettlers Web · board, hand, trade tray"] <-->|Seat state and user choices| WEB["WebSeat · seat and offer confirmation"]
    WEB <-->|Practice messages| E["JSettlers · authoritative game"]
    E -->|"① Robot-visible updates"| J["PlannerBrain and PlannerView · native menu"]
    J -->|"② Request via PlannerBridge"| PY["Python adapter · normalize board IDs and seat order"]
    PY -->|"③ Observation and legal actions"| POL["Persistent per-seat policy"]
    POL -->|"④ Menu choice or trade proposal"| J
    J -->|"⑤ Native command"| E
    E -->|Public events| R["Optional Practice replay"]
```

1. The Java robot client sees the board, its own exact hand, public awards and
   points, and visible resource information for other players.
2. Java supplies the current phase and enumerates native choices. The bridge
   talks to a persistent Python worker for each robot.
3. Python maps native hexes, vertices and edges to shared board coordinates and
   normalizes seat order around the first player. Public resource information
   informs beliefs about opponents.
4. The worker returns a choice from the current menu or a separate trade
   proposal with resource quantities and recipients.
5. Java submits the native command. The next decision uses the resulting board
   and hand. If a standard Practice worker fails, Java can fall back to the
   built-in strategy for planner moves and decline further domestic trades.

[Java robot adapter](https://github.com/charlestang06/catan-bot/blob/main/integrations/jsettlers/java/catanbot/jsettlers) ·
[Python observation mapping](https://github.com/charlestang06/catan-bot/blob/main/src/catan_bot/adapters/jsettlers.py) ·
[Market wrapper](https://github.com/charlestang06/catan-bot/blob/main/src/catan_bot/adapters/jsettlers_market.py) ·
[Annotated browser walkthrough](jsettlers-walkthrough.md)

| Host or mode | How a deal completes |
| --- | --- |
| Native JSettlers Practice bot offer | The first legal acceptance settles the deal through the engine. |
| Browser player offer | Replies register interest. The proposer confirms a willing seat and the server rechecks the current offer and funds. |
| Counter-enabled Practice | A revised price refers to a current offer. Withdrawal or replacement expires outstanding approvals, including identical-price reposts. |
| Production V9 evaluator | The evaluator runs its multi-offer market and applies its configured partner selection. Use the frozen manifest to identify the exact rules. |
| Historical neural checkpoint evaluator | The evaluator uses separate single-offer rules. Its results belong to that ruleset. |

JSettlers uses an unlimited bank. The planner’s lookahead uses its standard
resource-supply assumptions, and the live Java engine supplies the current
trade menu. See the [Practice guide](https://github.com/charlestang06/catan-bot/blob/main/integrations/jsettlers/README.md),
[web trade guide](https://github.com/charlestang06/catan-bot/blob/main/integrations/jsettlers/web/README.md), and
[production research protocol](https://github.com/charlestang06/catan-bot/blob/main/docs/v9-research.md) for the host-specific details.

## Simulator and Lanzenbrecher

The [Catanatron-backed simulator](https://github.com/charlestang06/catan-bot/blob/main/docs/simulator-report.md) supplies observations and
legal moves directly to Python policies. It is also the host for the production
V9 evaluator. Lanzenbrecher can join it as an external worker through the
[Open Seat integration](https://github.com/charlestang06/catan-bot/blob/main/integrations/lanzenbrecher/README.md). The bridge
synchronizes moves and settled trades to the worker’s replica. Its upstream
fair-search mode receives full referee state for replica maintenance and
samples hidden hands for search. In the other direction, a separate bridge
seats released V10 in the Lanzenbrecher client with the acting seat’s view and
events.

## Future work

| Area | What to build or verify |
| --- | --- |
| JSettlers and simulator parity | Grow replay fixtures around stale offers, counteroffer races, legal menus and post-payment moves. Document intentional host differences such as bank supply and settlement protocol alongside each fixture. |
| Decision inspection | Link a public replay event to the corresponding policy choice, legal alternatives, intended purchase, observed outcome and wall time. Keep private draws and exact rival hands out of public exports. |
| Colonist execution | Extend verified staged actions and pending-trade handling in authorized sessions. See the [staged execution design](https://github.com/charlestang06/catan-bot/blob/main/docs/colonist-staged-execution.md). |
| Physical board input | Supply a reader for perspective correction and terrain, number and piece recognition. Keep exact private state and legal actions as explicit inputs where the photo cannot establish them. |
| Policy confirmation | Evaluate candidates on disjoint confirmation boards with frozen policies, opponents and limits. Report paired outcomes, unresolved games, uncertainty and latency through the [V9 research workflow](https://github.com/charlestang06/catan-bot/blob/main/docs/v9-research.md). |
