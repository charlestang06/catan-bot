# Catan Agent for JSettlers2

Human play opens JSettlers Web by default. Choose **Play vs bots** in the browser.
Pass `--desktop` before the policy flag to use the Swing client.
[Web client and bot plugin instructions](web/README.md)

Launch three V10 opponents using the qualified sequential price ladder from the repository root.

```sh
./integrations/jsettlers/play.sh
```

The launcher default and `--v10` select the individualized ladder. It adapts premium offers to each opponent’s settlements and explicit refusals during play. Use `--v10-ladder` for the plain ladder shipped in `v10.0.0`. In the plain ladder’s four-bot qualification game, one player reached ten points on turn 46 and the referee recorded 36 settled trades. [Native ladder game receipt](../../docs/experiments/v10-strength/ladder/native/receipt.json)

Choose `--v10-hand-forecast` for the pilot with marginal hand forecasts, `--v10-joint-hand-forecast` for the pilot with joint forecasts, or `--v10-pilot` or `--v10-stock-hands` for the original pilot with sampled hands. `--v9-hand-forecast` selects the V9 forecast baseline. Each forecast-enabled worker tracks the resource and trade messages it receives from JSettlers. `CATAN_TRACE=true` includes forecast diagnostics for submitted offers. [Marginal forecast results](../../docs/experiments/v10-forecast-only/README.md) · [Joint forecast results](../../docs/experiments/opponent-hand-forecast/live/README.md)

Choose `--v10-ladder-forecast` to give the ladder marginal forecasts of each seller’s hand. The plain ladder won 34 of 72 matched development assignments and the forecast ladder won 32. [Forecast-ladder comparison and release decision](../../docs/experiments/v10-pr34-compare/REPORT.md)

For the 3-vs-1 challenge, launch `./integrations/jsettlers/play.sh --v10-joke`.
Start a classic four-seat Practice game with player trading enabled and all three
bot seats open. The bot that plays immediately after you is the carry. The other
two funnel bundles of cards to it for one card at a time. The carry can also pull
cards from both helpers on its turn before spending with the V9 planner. All
three decline your trades and prioritize blocking your production with the robber.
The terminal names the carry during setup.

Select a specific V9 pricing policy, V8, or tournament-trained opponents with a launcher flag.

```sh
./integrations/jsettlers/play.sh --negotiated-pricing
./integrations/jsettlers/play.sh --dynamic-v1
./integrations/jsettlers/play.sh --learned-contests
./integrations/jsettlers/play.sh --v8
./integrations/jsettlers/play.sh --human-trained
```

The experimental `--learned-contests` flag runs classic V9 with direct pricing and a settlement priority fitted to human games. The lobby label is **V9 opponents (learned contested settlements)**. The logged model is `public-planner-v9+v9-learned-contest+purchase-market-v1`. [Study and match results](../../docs/experiments/v9-learned-contests/README.md)

Launch with no flag for V10. The `--v9` and `--dynamic-trading` flags select the pinned V9 playing policy. The robber forecast guides blocking and victim choices, the neural model values purchases and incoming offers, and the dynamic trader selects an immediate offer price. It can invite any subset of the table, give or ask for up to two cards and make up to three submissions per own turn. The first player to accept legally gets the deal.

With the classic V9 planner, `--dynamic-v1` (also `--v9-dynamic-control`) selects direct pricing and `--negotiated-pricing` selects negotiated pricing. Both use the same robber, spending and incoming-trade decisions. The negotiated player can offer one card for a resource and raise to two after a refusal. On 512 matched boards with the frozen classic planner, negotiated pricing won 198 games to direct pricing’s 186, a gain of 2.34 percentage points (paired 95% interval −0.59 to +5.27). [Opening price comparison](../../docs/experiments/negotiated-pricing/README.md) · [Original dynamic trading evaluation](../../docs/experiments/dynamic-market-arena/README.md)

On a seven, the default scores each complete hand it could keep and discards toward the highest-valued one. The explicit `--v9-discard-value` flag selects that discard policy and V9 direct pricing. Choose `--v9-discard-heuristic` for the previous default's one-card discard heuristic, or `--v9-discard-search` to evaluate what the highest-scoring hands can buy at V9's next purchase opportunity. All three discard presets use V9 direct pricing.

To play against the planner from the matched V8 comparison, launch `./integrations/jsettlers/play.sh --v9-directed`. This V9 can make one offer to one player per turn. Its spending planner evaluates purchases and savings, and its trader considers what each side could buy after a deal.

Three variants use the same directed trading rules. Choose `--v9-robber` for the robber placement and victim planner, `--v9-neural-value` for neural spending and trade valuation, or `--v9-robber-neural-value` for both the robber forecast and neural valuation with directed offers. The window title and public replay identify which mode played.

In the JSettlers window, choose **Practice Game (against robots)**, keep the classic
board, and click **Create Game**. Sit in a seat and click **Start Game**. The
Practice server fills the open seats with Catan Agent players. Lock empty seats
before starting if you want fewer opponents. In the browser, bots draw their
names from Ali, Thomas, Mike, and Kidus.
The lobby title shows the selected mode. On each robot's first decision its
Python worker prints the native seat, policy class, and model identity in the
terminal. The default and `--v10` report an identity ending in `+opponent-specific-premium-ladder`. The plain `--v10-ladder` reports `+multi-offer-premium-ladder`. Classic V9 reports `model=public-planner-v9+purchase-market-v1` with direct pricing and `model=public-planner-v9+purchase-market-v2` with negotiated pricing. Tournament-trained opponents report `model=human-tournament-v2`. V8 reports `model=public-planner-v8` followed by its enabled planner extensions.

Human-trained opponents learn opening settlements and roads from championship
games. Their post-roll spending decisions use tournament purchases and recorded
human legal moves. They prioritize connected settlements and upgrade a settlement
to a city to free a piece when all five are on the board. V8 supplies tactical
win searches, player-trade pricing, and
the choice of midgame building locations. [Training and match results](../../docs/experiments/jsettlers-human-match/human_opponents/README.md)

The launcher uses a JDK (11 or newer) and the project's Python environment. On
the first run, it downloads and verifies the official JSettlers2 2.6.10 full JAR
and builds the adapter in `runs/jsettlers`. It runs `uv sync --locked` if
`.venv/bin/python` is missing. Set `JSETTLERS_JAR` to use an existing official
2.6.10 full JAR. [JSettlers2 release](https://github.com/jdmonin/JSettlers2/releases/tag/release-2.6.10)

Practice runs offline inside the desktop app. Each seated agent runs its own
persistent Python policy using the view of a JSettlers robot client.
The adapter supplies board geometry, the agent's own cards, public player state
and known resource counts, and a menu of moves for the current phase. JSettlers
applies the moves and resolves dice, builds, robber choices, development cards,
and trades. V8 and human-trained agents can offer one directed player trade per turn and respond to
offers from the player whose turn it is. JSettlers uses an unlimited bank. The
planner uses its standard resource-supply assumptions for lookahead, while
JSettlers determines the live trade menu.

V8 offers or accepts a player trade only when the partner has at most the
bot's visible victory points and the cards it receives exactly complete an
available road, settlement, city, or development purchase. It pays with cards
it can spare for that purchase. Two V8 bots can trade with each other when
their public scores are tied and the exchange qualifies for each of them.

Standard Practice opponents check whether accepting an offer would give the
active player the known resources for a winning city, settlement, or Longest Road build.
They decline if the public cards establish that finish only after the trade.
They can also play Road Building before rolling to claim a winning Longest Road.

Use `CATAN_TRACE=true ./integrations/jsettlers/play.sh` to log the agent's action
types. Trade decisions include the turn, proposer's public points, and cards
offered and requested in wood, brick, sheep, wheat, ore order. An acceptance
records the bot's reply; the server determines whether the exchange completes.
At the start of each bot turn, `Catan public VP estimate` lines show the native
seat, its held card count, the chance a randomly chosen card is a VP, and the
chance the hand contains at least one VP. These estimates use the public deck
and the last two observable opportunities to play a held card. The trace uses
only information available to every player.
If a Python worker fails or stops responding, that seat logs the reason and
falls back to the built-in JSettlers strategy for its planner moves. Standard
opponents decline further player trades. V10 Joke trades and robber moves run
in the local JSettlers adapter.

To review a match against the planners, start the desktop with public replay
recording enabled. You can combine this with `CATAN_TRACE=true`.

```sh
CATAN_REPLAY=true ./integrations/jsettlers/play.sh
```

At game start the terminal prints the path to a new
`runs/jsettlers/replays/practice-*.jsonl` file. The local Practice server records
the selected opponent mode, the board and ports, turns, dice, production,
placements, offers, completed trades with both sides of the exchange, robber moves, development purchases
and plays, road lengths, award holders and public points. A completed match
ends with the server's final scores, including revealed victory points.
Private draws and chat stay out of the file. Recording starts with a new game.

## Play V11 or V12 in tabletop Practice

For the finite-bank server and a choice of accepted prices and counteroffers,
run `./integrations/jsettlers/play.sh --tabletop --v12`. Add `--browser`
before the version flag to play with the same rules in a browser. Use `--v11`
with the restored evaluator to play the posterior-counteroffer policy. Substitute `--v8`, `--v9`,
or `--v10` to play a Python planner. The [tabletop walkthrough](../../website/run.md#play-tabletop-practice)
and [V11/V13 setup](../../website/v13.md#play-the-scored-buyer-in-desktop-practice)
cover the other installations. Developers can set `JSETTLERS_TABLETOP_SOURCE`
to a local checkout of the fork to rebuild the overlay from local sources.

To test one complete four-seat game on the same local referee, run the launcher
with a version flag and `--check-game`, for example
`./integrations/jsettlers/play.sh --tabletop --v13 --check-game`.
The command prints the recording directory under `runs/jsettlers/`, verifies
the model identities, winner and finite bank at each decision, and audits
V13's recorded price choices against the actual payments. The referee recording
includes private hands and development cards.

With the restored evaluator available, run the focused Python protocol and
payment tests from the repository root.

```sh
PYTHONPATH="$COLONIST_V13_EVALUATOR/src:integrations/lanzenbrecher:integrations/jsettlers" \
  .venv/bin/python -m pytest -q -o pythonpath= integrations/jsettlers/test
```

On Apple Silicon, configure the authorized native Compact256 package as described in the [V12 setup guide](../../website/run.md). From the repository root, open the Swing client with three V12 opponents.

```sh
./integrations/jsettlers/play.sh --v12
```

Choose **Practice Game (against robots)** in the lobby. Create a classic four-player game, sit in any seat, and start the game. Each robot runs its own 256-visit native worker. JSettlers handles player trades asynchronously. The server announces revised prices and completed discard resources to the whole table. Run `./integrations/jsettlers/play.sh --v12 --smoke` to verify the package, compile the bridge, and check the three local robot connections.
