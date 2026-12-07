# Play and follow an agent in JSettlers

JSettlers is the game engine behind the local browser table. Once you [start the browser game](run.md#play-against-the-agent), choose **Play vs bots** to take one seat against three bots. You can follow this walkthrough even if you have yet to work with the code.

## Opening placement

![JSettlers Web during setup, with callouts for settlement sites, the turn prompt, and the player list](../docs/assets/jsettlers/opening.png)

1. **Board.** Select a highlighted corner of a hex tile for your settlement. The tiles touching that corner determine which resources it can produce on future rolls.
2. **Turn prompt.** After placing the settlement, select one of the highlighted edges to place its road. The road gives you a direction to expand in later.
3. **Players.** The player list shows points and card totals. You can see your own resource types in your hand.

Each player places two starting settlements and two roads. You receive the resources from the producing tiles next to your second settlement. See [the Catan concepts guide](concepts.md) for the rules that matter when building a bot.

## From the roll to the end of a turn

The turn prompt shows your next decision. After a roll, the engine gives out resources from matching tiles or handles the robber and any required discards on a seven. You can then spend cards to build, buy a development card, trade, or end your turn when you are done.

When you move the robber after a seven or a Knight, look for opponents with a settlement or city beside the new tile and at least one resource card. If several qualify, **Choose a player to rob** opens. If only one qualifies, you draw from that player automatically. If nobody qualifies, the robber just blocks the tile. The card is drawn at random. **Activity** names the stolen resource for you and the player you robbed. Everyone else sees who stole from whom.

Bots get their own view of the same game. When a move applies, the engine updates the board and each affected hand before asking for another decision. [Follow the same turn from the bot's seat.](architecture.md#follow-a-turn)

## From an offer to a build

Suppose you have wood, sheep, wheat, and a spare ore, with an open settlement site connected to your road. One brick completes the cost. You can offer the ore for brick and build once the payment clears, provided the site is still legal.

![JSettlers Web with callouts for the offered cards, a willing partner, and the hand before payment](../docs/assets/jsettlers/trade.png)

1. Choose **Offer trade**. Pick the cards you give, the cards you want, and whom to invite. The screenshot shows a pending offer in a demonstration room.
2. Select a checked seat to confirm the exchange after that player accepts. Their acceptance signals that they are willing to trade.
3. Check your hand after confirmation. The engine rechecks the offer and both hands before moving the cards. In the example, the new brick lets you choose the settlement.

In [tabletop Practice](run.md#play-tabletop-practice), the trade panel lists each invited seller and their reply. If someone names a different price, compare the cards under **You give** and **You get**. Once the replies are in, choose **Trade** next to the price you want. You can also **Withdraw offer** and propose new terms on the same turn. The **Resource bank** shows how many cards of each type are left.

![The tabletop trade panel beside the board shows an offer of one wood for one brick. One seller asks for two wood, one accepts the original, and one declines. The remaining bank stock appears below the seats.](../docs/assets/jsettlers/tabletop-trade.png)

[How bot offers and simulator offers settle](adapters.md#jsettlers-practice)

## Inspect a game

Enable traces and public replays when starting Practice:

```sh
CATAN_TRACE=true CATAN_REPLAY=true ./integrations/jsettlers/play.sh
```

The terminal identifies the bot policy. Open the printed `runs/jsettlers/replays/practice-*.jsonl` path and follow an offer through the reply, payment, and next move. A public replay includes the revealed final scores in completed games.

## Follow a Practice game into the code

The browser sends your choices to JSettlers. A separate robot connection sends each bot's choices to the same engine. Start with the [adapter diagram](adapters.md#jsettlers-practice), then open the {repo}`launcher <integrations/jsettlers/play.sh>` or the {repo}`browser code <integrations/jsettlers/web/public/app.js>`.

For flags and setup options, see the {repo}`Practice launcher guide <integrations/jsettlers/README.md>` and {repo}`web client guide <integrations/jsettlers/web/README.md>`.
