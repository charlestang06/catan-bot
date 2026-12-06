# Agent versions

| Version | Starting pieces | Ordinary play | Player trades |
| --- | --- | --- | --- |
| V8 | Planner scores sites and routes | Explicit rules and short plans | Goal-directed and priced offers |
| V9 | Graph model for settlements, planner for roads | Learned purchase values, tactical rules, bounded search | Direct prices, several offers per turn |
| V10 | Inherits the released V9 opening | Inherits pinned V9 ordinary play | Tries a sequence of prices and audiences |
| V11 research | Small learned settlement model, V9 opening roads | Compressed Lanzenbrecher model and a same-turn finish check | V10 ladder with a learned trade guard |

**On GitHub `main`**, the default is the individualized V10 ladder. The **`v10.0.0` release** defaults to the plain ladder. The [V11 chapter](v11.md) describes a separately qualified Apple M3 research configuration.

```{toctree}
:maxdepth: 1

v8
v9
v10
v11
neural
```
