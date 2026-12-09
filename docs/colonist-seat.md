# Connect a bot to a Colonist referee

The Colonist adapter uses one seat protocol for every model. The referee
launches one worker per seat for the lifetime of a game and exchanges JSON
Lines on stdin and stdout. The worker selects from the referee's ordered
menu and returns an index into that menu.

```sh
python -m catan_bot.adapters.colonist seat --seat 0 --policy v9
```

The seat command includes V8, the V9 pricing variants, and the published
V10.0.0 ladder. The V10 loader reads the pinned release commit from local Git
and loads it in isolation. A checkout missing that commit can fetch the
`v10.0.0` tag. [V10 release](https://github.com/charlestang06/catan-bot/releases/tag/v10.0.0)

To plug in another model, provide an importable factory that takes the seat ID
and returns a policy with `act(observation) -> Action`. The same factory works
in the seat command and the replay command. Policies can also implement
`propose_quote(observation, history)` and
`choose_partner(observation, quote, willing)`. A move-only policy passes on
initiating a trade and withdraws if asked to choose a partner.

```sh
python -m catan_bot.adapters.colonist seat --seat 0 --model-factory my_model:create_policy
```

A local referee embedding the adapter can pass the policy object directly to
`BotSeat(seat, policy)` and call `handle(request)`. For a stateful native
model, bind the policy to the authoritative referee first and keep its private
state and step stream inside that backend. V12 and V13 use this same seat
boundary in the verified seeded replay. The public JSON Lines stream and the
saved live screenshots do not supply a native game's private state.
[Replay command](colonist-local-scenarios.md#run-a-seat-policy-on-recorded-decisions)

The referee owns the game, credentials, turn clock, legal actions, and card
transfers. The worker only needs the acting seat's private cards and the
information visible to that seat. Its three operations cover base four-player
play, ordinary trade replies, outbound prices, and selection among players
who accepted the original terms. Counteroffers and expansion rules require
additional policy support.

## Requests and replies

Each request sends `format: "catan-bot.colonist-seat"`, `version: 1`, a
nonnegative integer `decision_id`, an `op`, and an `observation` in the
existing versioned observation format. Keep seat and board IDs stable for the
match. The host maps its action IDs to the ordered `legal_actions` array.
`observation.context.version` tracks the game position. `decision_id` increases
for each worker call, including calls made at the same position while trading.
Retry the most recent call with the same payload and ID to get the same reply.
[Observation schema](perception.md#versioned-observation-json)

For Year of Plenty, supply the visible bank counts when available. The worker
uses them to exclude draws that exceed a pile and sends the policy only
two-card draws when the bank can supply two. Without counts, a two-card
choice in the menu is enough to rule out a one-card draw. The returned
`action_index` still refers to the original menu.

| Operation | Additional request fields | Reply |
| --- | --- | --- |
| `move` | For a trade reply, supply `TRADE_RESPONSE`, its current `TradeOffer`, and the legal replies bound to that offer ID | `action_index` is the zero-based index into that request's legal menu |
| `quote` | For the turn owner after rolling, send `history` with `remaining` and optional `declined`, `attempted`, and `settled` | `proposal` gives `audience`, `give`, and `receive` from the proposer's perspective, or `null` to proceed with normal play |
| `finalize` | Send the owner's observation at the quote's game position, the open `quote`, and `willing` seat IDs that accepted those terms | `partner` names a willing seat, or is `null` to withdraw |

Quote history uses `[seat, give, receive]` rows for declined and attempted
prices in the current material position and `TradeOffer` records for settled
trades in the current turn. A quote has `quote_id`, `version`, `turn`,
`proposer`, `audience`, `give`, and `receive`. Resource vectors are ordered
wood, brick, wool, wheat, ore. The `quote_id` identifies a posted offer and
stays fixed while replies arrive. The referee tracks new replies and invalidates
open offers if the board or funds change.

The worker echoes `decision_id`, `seat`, `op`, and `observation_version`.
Commit a move only if the corresponding decision, seat, and menu are still
current. For a trade, recheck the offer ID, willingness, and both hands at
settlement. A willing reply leaves the hands unchanged. Delegate timeout and
process restart behavior to the referee. Closing stdin ends the worker.

## Check the connection

```sh
python -m pytest -q tests/test_colonist_seat.py
```

The test runs the worker's stdio entry point and routes a game from first
placement to a winner through the local referee and its multi-recipient market.
It checks retry behavior, seat and position binding, offer settlement, and card
conservation.
The [local browser scenarios](colonist-local-scenarios.md) verify the related
UI transitions and can record a trace of the local game.

The production Play vs. Bots lobby was checked in a guest game against three
built-in opponents. The browser renders the board on a canvas and exposes
player counts and short log rows alongside it. Production still needs a
first-party bot-seat binding that supplies the authoritative view and commits
the selected action.
