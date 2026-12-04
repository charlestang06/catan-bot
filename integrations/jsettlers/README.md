# Catan Agent for JSettlers2

Launch three V9 opponents with dynamic trading from the repository root.

```sh
./integrations/jsettlers/play.sh
```

Select a specific V9 pricing policy, V8, or tournament-trained opponents with a launcher flag.

```sh
./integrations/jsettlers/play.sh --negotiated-pricing
./integrations/jsettlers/play.sh --dynamic-v1
./integrations/jsettlers/play.sh --v8
./integrations/jsettlers/play.sh --human-trained
```

The launcher loads V9 and its model weights from the Python package. Launching with no flag or with `--dynamic-trading` selects the original V1 pricing policy. Dynamic opponents can invite any subset of the table, give or ask for up to two cards and make up to three submissions per own turn. The first player to accept legally gets the deal. [Trading evaluation](../../docs/experiments/dynamic-market-arena/README.md)

With `--negotiated-pricing`, a player considering a two-card payment for one card can first offer one card if a second offer fits the turn budget. After an unanswered or refused offer, it can raise the price. With `--dynamic-v1`, the player selects a price for the current offer without evaluating a cheaper opener and a possible second offer together. On 512 paired boards, negotiated pricing won 198 games to V1’s 186. The estimated gain was 2.34 percentage points, with a 95% interval from −0.59 to +5.27. [Negotiated pricing study](../../docs/experiments/negotiated-pricing/README.md)

In the JSettlers window, choose **Practice Game (against robots)**, keep the classic
board, and click **Create Game**. Sit in a seat and click **Start Game**. The
Practice server fills the open seats with Catan Agent players, shown as
`extrabot 1`, `extrabot 2`, and `extrabot 3`. Lock empty seats before starting if
you want fewer opponents.
The lobby title shows the selected mode. On each robot's first decision its
Python worker prints the native seat, policy class, and model identity in the
terminal. Negotiated V9 reports `model=public-planner-v9+purchase-market-v2`. Original V9 dynamic pricing reports `model=public-planner-v9+purchase-market-v1`. Tournament-trained opponents report `model=human-tournament-v2`. V8 reports `model=public-planner-v8` followed by its enabled planner extensions.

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

Practice bots also check whether accepting an offer would give the active player
the known resources for a winning city, settlement, or Longest Road build.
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
If a Python worker fails or stops responding, that seat logs the reason,
declines further player trades, and continues building and trading with the
bank using the built-in JSettlers strategy.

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
