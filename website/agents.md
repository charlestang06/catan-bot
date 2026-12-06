# Agent versions

Each version guide explains how the player makes decisions, what changed from the previous version, and what the experiments found.

| Version | Starting pieces | Ordinary play | Player trades |
| --- | --- | --- | --- |
| [V8](v8.md) | Planner scores sites and routes | Explicit rules and short plans | Goal-directed and priced offers |
| [V9](v9.md) | Graph model for settlements, planner for roads | Learned purchase values, tactical rules, bounded search | Direct prices, several offers per turn |
| [V10](v10.md) | Inherits the released V9 opening | Inherits pinned V9 ordinary play | Tries a sequence of prices and audiences |
| [V11 Practice](v11.md) | Learned settlement model and V9 opening roads | Compressed value model and a same-turn win check | Sequential offers and counteroffers priced over plausible whole-card hands |
| [Compact256](v11.md#compact256-preview) | 256-visit tree search | 256-visit tree search with a 4-bit Lanzenbrecher model | Native Lanzenbrecher offer pricing and replies |

## Which version am I running?

**On GitHub `main`**, the default is the individualized V10 ladder. The **`v10.0.0` release** defaults to the plain ladder. On this branch, `--v11` launches the counteroffer player from the installed local V11 research checkout. Use `--v11-compact256` on this branch to launch the separate Apple Silicon preview.

See {repo}`the simulator CLI <src/colonist_rl/cli.py::main>` and {repo}`the JSettlers launcher <integrations/jsettlers/play.sh>` for policy selection.

```{toctree}
:maxdepth: 1

v8
v9
v10
v11
neural
```
