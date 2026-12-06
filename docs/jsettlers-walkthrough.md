# Play and follow an agent in JSettlers

Run the local web client from the repository root. Enter a name and choose
**Play vs bots** to take one seat against three V9 planners.

```sh
./integrations/jsettlers/play.sh --v9
```

The browser opens at [JSettlers Web](http://127.0.0.1:8765/). The launcher
requires JDK 11 or newer and the project Python environment. Use
`--desktop --v9` for Swing.
See the [launcher guide](https://github.com/charlestang06/colonist-rl/blob/main/integrations/jsettlers/README.md) for prerequisites,
policy flags and troubleshooting.

## Opening placement

![JSettlers Web during opening placement, with numbered callouts for the legal intersections, turn prompt and player panel](assets/jsettlers/opening.png)

1. **Board.** The highlighted intersections are legal settlement targets. The
   tiles around each intersection determine resource types and production
   numbers. Ports and available road directions affect expansion.
2. **Turn prompt.** The server expects a settlement now. Once it applies the
   placement, a new decision presents the connected road edges.
3. **Players.** The seat list shows public scores and card totals. A bot deciding
   its own placement sees the board from its own seat. The highlights show
   legality for the browser player.

In V9 the opening graph network ranks legal settlement sites. Settlement and
road are separate decisions. During setup the engine also determines the
placement order and awards the resources adjacent to each second settlement.
See the [V9 architecture](https://github.com/charlestang06/colonist-rl/blob/main/README.md#v9-architecture) for the policy entry points.

## From the roll to the end of a turn

```mermaid
flowchart TD
    A["Setup complete · the engine opens the first turn"] --> B["Before roll · handle legal development-card plays or roll"]
    B --> C{"What did the engine roll?"}
    C -->|Production number| D["Engine distributes resources · refresh the hand"]
    C -->|Seven| E["Resolve discards, robber placement and any steal through legal menus"]
    E --> F
    D --> F{"Post-roll · can V9 prove a win from here?"}
    F -->|Yes| G["Take the next legal step of the winning sequence"]
    F -->|No| H{"Can a worthwhile quote fund a purchase within the offer budget?"}
    H -->|Yes| I["Invite opponents · wait for the engine to resolve the offer"]
    H -->|No| J["Rank purchases, maritime trades and saving · eligible moves may get bounded lookahead"]
    J -->|Continue| G
    J -->|Save the hand| K["End turn · another seat becomes active"]
    I --> L["Refresh the hand and legal menu after a deal or failed quote"]
    G --> M{"Did the game finish?"}
    M -->|No| L
    M -->|Yes| N["Engine declares the winner"]
    L --> F
    K --> B
```

This diagram summarizes the V9 decision path. Special prompts such as choosing
a robber victim or selecting Year of Plenty resources get their own legal menu.
During an opponent’s turn, an incoming offer can trigger a separate decision.
V9 weighs what the trade buys for each side and can reject a trade when known
cards show it would enable the active player to win. Opponent hand estimates
come from public evidence and carry uncertainty.

## From an offer to a build

![JSettlers Web showing a pending trade with numbered callouts for the offer, partner confirmation and hand](assets/jsettlers/trade.png)

1. **Standing offer.** The two sides show what the proposer gives and receives.
2. **Partner confirmation.** The invited seat has accepted. The proposer can
   select the checked seat to send the confirmation.
3. **Hand.** The displayed hand still reflects the position before payment.
   A successful confirmation changes both hands and closes the offer.

This capture uses a controlled four-seat local room with human-controlled
seats to show the pending state. Native bot offers can use a different
settlement path. See [trade behavior by host](adapters.md#jsettlers-practice).

```mermaid
sequenceDiagram
    participant P as Browser proposer
    participant W as Web gateway
    participant R as Invited seat
    participant E as JSettlers
    P->>W: Publish cards and recipients
    W->>E: Send regular JSettlers offer
    E-->>R: Deliver invitation
    R->>W: Accept the current offer
    W-->>P: Show willing partner · hands unchanged
    P->>W: Select that partner
    W->>E: Submit the selected exchange
    alt Current offer and exact cards available
        E-->>P: Completed trade and new hand
        E-->>R: Completed trade and new hand
    else Offer replaced, withdrawn, or invalid
        W-->>P: Confirmation fails · refresh the offer state
    end
```

For an illustrative V9 decision, suppose the active bot has brick, sheep and
wheat, a spare ore and an open legal settlement site. A quote offering ore for
wood could fund the settlement. After a completed exchange the bot gets a
fresh menu and decides whether to build. If the site is unavailable or the
quote fails, it revisits the remaining options. This example describes a
possible decision and is independent of the screenshot.

## Inspect a game

```sh
CATAN_TRACE=true CATAN_REPLAY=true ./integrations/jsettlers/play.sh --v9
```

The terminal identifies the policy and logs actions and trade replies. Use the
printed `runs/jsettlers/replays/practice-*.jsonl` path to review public
events, including completed payments and builds. Compare the offer, reply,
payment and next action in that order. The replay records revealed final
scores in completed games and excludes private draws and chat.
See [adapter architecture and future work](adapters.md).
