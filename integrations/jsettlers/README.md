# Catan Agent for JSettlers2

Launch the desktop client from the repository root.

```sh
./integrations/jsettlers/play.sh
```

In the JSettlers window, choose **Practice Game (against robots)**, keep the classic
board, and click **Create Game**. Sit in a seat and click **Start Game**. The
Practice server fills the open seats with Catan Agent players, shown as
`extrabot 1`, `extrabot 2`, and `extrabot 3`. Lock empty seats before starting if
you want fewer opponents.

The launcher uses a JDK (11 or newer) and the project's Python environment. On
the first run, it downloads and verifies the official JSettlers2 2.6.10 full JAR
and builds the adapter in `runs/jsettlers`. It runs `uv sync --locked` if
`.venv/bin/python` is missing. Set `JSETTLERS_JAR` to use an existing official
2.6.10 full JAR. [JSettlers2 release](https://github.com/jdmonin/JSettlers2/releases/tag/release-2.6.10)

Practice runs offline inside the desktop app. Each seated agent runs a
persistent Python `PlannerPolicy` using the view of a JSettlers robot client.
The adapter supplies board geometry, the agent's own cards, public player state
and known resource counts, and a menu of moves for the current phase. JSettlers
applies the moves and resolves dice, builds, robber choices, development cards,
and trades. Agents can offer one directed player trade per turn and respond to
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
If a Python worker fails or stops responding, that seat logs the reason,
declines further player trades, and continues building and trading with the
bank using the built-in JSettlers strategy.
