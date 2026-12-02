# Catan opening and robber stack, routes, and award defense

Use corrected standard Catan, matched seeds and shared chance tapes,
persistent opponents, original legal menu actions, and no domestic
offers. Every focal arm keeps the same immediate-win guard.

| Lane | Board IDs | Comparison |
| --- | --- | --- |
| Opening and robber stack | 169198000–169198023 | Guarded raw, fixed recipe at both initial settlements, frozen victim-only robber, and both. Cross both lineups on each board with four focal seats. |
| Destination roads | 169199000–169199011, with a separate persistence role starting at 169199100 if supported | Keep setup and the rest of play fixed. Compare a scorer that plans to a named site or port with the current planner. Audit full route costs, conversion and cost of abandoned edges before testing persistence. |
| Longest Road defense | 169200000–169200011 | Compare the current specialist buffer with minimum credible defense when holding the award. Pair exact board states and gameplay, preserving tie retention and accounting for blocks and cuts. |
| Largest Army defense | 169201000–169201011 | Run a separate held-award test based on public Knight counts and the response window. Compare exact choices and wins against the same parent strategy. |
| Shared post-roll planner | 169202000–169202011 | Cross destination-aware scoring and Longest Road defense scoring on the strongest opening/robber base, and retain guarded raw and fixed Knight/city full-game controls. Both scoring hooks consume the same projected turn. |

Freeze all four opening/robber arms before computing outcomes.
Use mixed-table wins as the main endpoint. On raw setup, the frozen
victim-only contrast repeats the earlier experiment exactly at policy
level. Compare the stack with both single-change arms. Resample whole
boards across both lineups for pooled estimates. Track VP, exact
changes and preserved robber tiles as secondary outcomes.

Select the follow-on base by mixed wins, then heuristic wins, then
fewer active changes, then arm order. Freeze it and both planning
components before opening the new crossed panel. Run the crossed
planner comparison as an experimental check of competing uses of
resources. Separate Army defense from this post-roll scorer so the
Army experiment can evaluate playable Knights at their legal timing.
