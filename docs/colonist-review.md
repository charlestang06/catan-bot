# Review Colonist.io decisions

Use the review command on a saved position from a completed game.
See the [browser guide](browser.md#official-play-vs-bots) for attached
testing against three built-in bots and the
[referee worker](colonist-seat.md) for a game-server integration.

## Run a recorded trade decision

From the repository root, in the project's Python environment, run the V9
planner on an incoming offer from the completed guest game. Use `--policy v8`
to evaluate the same position with the rule-based planner.

```sh
evidence=docs/assets/colonist-walkthrough-2026-11-04
python -m catan_bot colonist-review --policy v9 \
  --annotation "$evidence/02-incoming-trade.annotation.json" \
  --screenshot "$evidence/02-incoming-trade.jpg"
```

Kati offered Donni one lumber for one grain. The saved annotation records the
guest's hand, the board and pieces, public player counts, bank, and the binary
reply menu. The earlier wide view confirms board details partly covered by the
trade panel. Seats are numbered from the first regular-turn player, Eilis. The
offer ID and position version are local labels. The visible log is partial, so
the annotation supplies no event history or exact opponent resource types.
[Incoming offer](assets/colonist-walkthrough-2026-11-04/02-incoming-trade.jpg) ·
[Wide view](assets/colonist-walkthrough-2026-11-04/01-setup-complete.jpg) ·
[Controls and walkthrough](colonist-controls.md)

The JSON result identifies the policy, screenshot hash, position version,
seat, phase, and selected action. `ACCEPT_TRADE` expresses willingness. The
proposer still chooses a partner, and only a completed trade changes the hand.
This sample gives the policy an accept/reject menu. The panel's edit pencil is a separate
counteroffer path. [Observed trade flow](colonist-controls.md#responding-to-another-players-offer)

## Review another decision

Save a screenshot from a completed game and transcribe the position into the
existing verified capture format. Include the visible board, public counts, the
acting seat's own cards, phase, and supported legal choices. Bind the annotation
to the original image with its SHA-256. Keep unknown bank counts unset and
leave incomplete log evidence outside the observation. Each review runs one
policy decision. A full replay needs verified state across decisions and a
complete event history. [Capture format](perception.md#annotated-screenshots) ·
[Log evidence](colonist-log-semantics.md#evidence-provenance-and-remaining-integration)

A Python policy that implements `act(Observation) -> Action` can use the same
adapter. The action must match the recorded menu.

```python
from catan_bot.adapters.capture import read_capture
from catan_bot.adapters.colonist.review import review_decision
from catan_bot.planner.v9 import V9Policy

capture = read_capture("capture.annotation.json", "capture.jpg")
action = review_decision(capture, V9Policy().act)
```

## Connect to a first-party game referee

The [bot seat worker](colonist-seat.md) accepts player observations and returns
move, price, and trade-partner decisions over JSON Lines. A game server can
use it at the referee boundary described below.

| Data or operation | Existing bot integration point |
| --- | --- |
| Visible tiles, tokens, ports, pieces, and stable site IDs | Map to `BoardSpec`, `Building`, and `Road`. Keep ID mappings stable across decisions. |
| Own hand, public board and supply, turn state, and legal choices | Build the acting seat's `Observation` and `DecisionContext`. Pass the menu to the policy and bind its `Action` to the same position. |
| Setup placements, purchases, robber and victim choices, discards, and card effects | Preserve separate decisions when the game asks for them. A selected build preview is awaiting confirmation until the board changes. |
| Several outstanding offers and partner-specific replies | Bind each action to the offer and partner. A willing reply and a finalized payment are different events. |
| Confirmed events and refreshed state | Apply only reported transitions. Preserve gaps and unknown card identities when updating beliefs. |

Outbound pricing and counteroffers need the referee's market lifecycle as well
as the per-decision policy interface. The staged browser executor exercises
confirmed transitions on a local fixture. [Local fixture executor](colonist-staged-execution.md)

Run `./integrations/jsettlers/play.sh` to play against this checkout's default
agents in your browser. The published tabletop Practice guide covers V8 through
V13 and their runtime requirements. [Browser Practice](https://github.com/charlestang06/catan-bot/blob/main/website/run.md#play-tabletop-practice)
