# Deterministic Catan turn wins

Commit `f05b75ce` adds a public proof search and route follow-through. It checks original legal menu items in post-roll standard corrected games from seven known VP. It simulates paid roads, settlements, cities, and maritime trades using current bank lower bounds, with the Longest Road incumbent in the search state. The breadth-first search stops after 1,536 attempted transitions. It takes a verified immediate win first and otherwise falls back to the race teacher when it finds no proof.

Follow-through verifies the teacher’s selected route or the search proof. It checks the new observation and exact menu after each action, intersects fresh and previously established bank evidence, and verifies the remaining route again before acting.

## Corrected-engine replay

| Case | Parent | Search only | Follow-through only | Combined |
|---|---:|---:|---:|---:|
| Race-22 | No | Yes | No | Yes |
| Race-31 | No | Yes | Yes | Yes |

The replay matched both original reviewed observations and baseline action sequences. Race-22’s search found a three-action win via roads 2 and 9 with an intervening brick-for-wood harbor trade. Race-31 finished the ranked route via road 48, two sheep-for-wheat trades, and city 39. The pilots diagnose known failures. The fresh sample below uses separate seeds.

## Fresh board census

Twelve boards (169010000–169010011) supplied all four focal seats per board against heuristic opponents with domestic offers suppressed. A baseline teacher rollout on each seat supplied the common observed decision prefix. At each arm’s first changed action in a game, its own corrected simulator continuation ran to the final winner. For changed turns, all four arms were also replayed from the first disagreement that turn through turn end.

The 333 near-ten post-roll decisions included 13 changed decisions across nine turns on six boards. An independent corrected simulator replay validated all 36 distinct multi-action proofs at their observed states. Among 958 candidate immediate-win actions, 14 decisions offered immediate wins. Every arm took an immediate win in all 14. The search-only arm reached the transition cap 12 times. The combined arm reached it 11 times.

| Arm | Same-turn wins on nine changed turns | Final focal wins out of 48 | Overall decision latency p95 | Near-ten latency p95 |
|---|---:|---:|---:|---:|
| Parent | 7 | 17 | 15.83 ms | 38.87 ms |
| Search only | 9 | 17 | 16.12 ms | 55.37 ms |
| Follow-through only | 8 | 17 | 15.88 ms | 39.87 ms |
| Combined | 9 | 17 | 15.95 ms | 52.94 ms |

Each replayed match retained the parent’s final winner. The paired board bootstrap was [0, 0] percentage points because each of the 12 observed board deltas was zero. Under independent board sampling, the exact one-sided 95% upper bound on the probability of a board with any final-winner change is 22.1% for each variant. The data show faster conversions on two fresh changed turns and leave population win-rate gains unresolved.

Latency estimates use 4,029 baseline focal decisions, with wrapper overhead measured directly and parent runtime added when the wrapper called the cached parent. The reported run took 30.74 seconds with two workers. The preceding repeat gave the same action and winner counts. Its near-ten p95 was 48.15 ms for the parent, 67.15 ms for search only, 49.49 ms for follow-through only, and 64.32 ms for combined.

The executable study is `tools.turn_win_study`. Canonical evidence is in
`runs/first-wave/turn/repeated/`, including `pilot.json`, `holdout.json`,
and twelve board journals. The focused test command passed 100 tests and
13 subtests. Ruff lint and format checks passed.
