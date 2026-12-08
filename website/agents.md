(agent-versions)=
# Choose an agent

A **policy** is the part of the bot that chooses a move or decides whether to trade. Version numbers name particular combinations of policies. A new version may change how the bot trades while keeping the same opening and building decisions. Start with [how the agent sees and plays a turn](concepts.md) if these pieces are new to you.

## Which version am I running?

A regular checkout starts with the **individualized trade ladder (V10)**. To play a game or run a simulation, follow the [quickstart](run.md). For the optional Apple Silicon player, see [how to run Compact256](v12.md#run-compact256-on-apple-silicon).

Use the exact variant name when reporting a bug or comparing games. The default V10 and the V10 release respond differently to failed offers. The V11 and V12 players also have different trading rules and runtime requirements. {repo}`Practice launcher options <integrations/jsettlers/play.sh>` · {repo}`Simulator options <src/colonist_rl/cli.py::main>`

## Earlier planner versions

V3 through V7 appear as historical planner configurations. Their setups and
trade rules are documented with the original studies. Start with the
[historical archive](archive.md) and use the exact revision and settings recorded
in the study. The protected-price V2 prototype has its own archived protocol
and source overlay. {repo}`Planner history <docs/experiments/README.md>` ·
{repo}`Protected-price archive <docs/experiments/protected-price-confirmation/RESULT.md>`

## What each agent does

(agent-v8)=
### Rule-based planner (V8)

Explicit rules score opening sites and compare plans such as building a road toward a settlement or saving for a city. [How the rule-based planner plays](v8.md)

(agent-v9)=
### Learned move scores and lookahead (V9)

Adds learned scores for placements and purchases and simulates a few possible futures before changing certain moves. The production market supports multiple offers per turn. [How learned scores and lookahead fit together](v9.md)

(agent-v10)=
### Sequential trade pricing (V10)

Keeps the earlier move policy and changes how it offers trades. The plain ladder shipped in the `v10.0.0` release. The default on `main` also adjusts its offers based on how each rival has responded. [How V10 chooses its next offer](v10.md)

(agent-v11)=
### Compact local policy (V11)

Combines small learned models for placements, moves, and trade decisions. The research checkout runs stock V11 and the later counteroffer variant on Apple Silicon. The counteroffer variant also runs in Swing and browser tabletop Practice. [How the two V11 variants differ](v11.md)

(agent-v12)=
### Compact256 native search (V12)

Searches possible placements and moves using a compact model. A separate native trader handles offers, replies, and counteroffers. Available in the production simulator and in Swing and browser Practice with the Compact256 package. [How Compact256 searches and trades](v12.md)

(agent-v13)=
### Model-scored trade buyer (V13)

Keeps Compact256 for placements, moves, and seller replies. When the turn owner has a choice of prices, it compares the two price recommendations from V12 and V11. The tagged release runs in the simulator. The [tabletop Practice launcher](v13.md#play-the-scored-buyer-in-desktop-practice) runs the same buyer in Swing and in your browser. [How the scored buyer decides what to pay](v13.md)

### Experimental neural policy

A separate graph policy learns choices across the whole game, including trades. Its results depend on its opponents. [How the experimental policy learns](neural.md) · [Why reinforcement learning struggles in Catan](reinforcement-learning.md)

```{toctree}
:maxdepth: 1
:hidden:

v8
v9
v10
v11
v12
v13
neural
```
