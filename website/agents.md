# Agent versions

Each version guide explains how the player makes decisions, what changed from the previous version, and what the experiments found.

| Version | Starting pieces | Ordinary play | Player trades |
| --- | --- | --- | --- |
| [V8](v8.md) | Planner scores sites and routes | Explicit rules and short plans | Goal-directed and priced offers |
| [V9](v9.md) | Graph model for settlements, planner for roads | Learned purchase values, tactical rules, bounded search | Direct prices, several offers per turn |
| [V10](v10.md) | Inherits the released V9 opening | Inherits pinned V9 ordinary play | Tries a sequence of prices and audiences |
| [V11 research](v11.md) | Small learned settlement model, V9 opening roads | Compressed Lanzenbrecher model and a same-turn finish check | V10 ladder with a learned trade guard |
| [V12 Compact256](v12.md) | Native fair search | Native fair search with a compact model | Native offers, replies, and counteroffers |
| [V13 scored buyer](v13.md) | V12 native fair search | V12 native fair search | Uses the value model to choose between native and V11’s final price |

## Which version am I running?

**On GitHub `main`**, the default is the individualized V10 ladder. The **`v10.0.0` release** defaults to the plain ladder. The [V11 chapter](v11.md) describes a separately qualified Apple M3 research configuration. Select [V12 Compact256](v12.md) explicitly in local Practice. [V13](v13.md) runs in the production simulator through its source release.

See {repo}`the simulator CLI <src/colonist_rl/cli.py::main>` and {repo}`the JSettlers launcher <integrations/jsettlers/play.sh>` for policy selection.

```{toctree}
:maxdepth: 1

v8
v9
v10
v11
v12
v13
neural
```
