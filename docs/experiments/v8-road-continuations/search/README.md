# Choosing a Longest Road edge with five turns of public search

**Keep stock v8.** On 32 independent boards public five-turn search won nine games and stock won ten. The sole intervention cost a stock win. Its four forecasts predicted that the new road would ease pressure from a rival and often secure settlement 31. In the actual game a rival closed that site two turns later. [Paired results and forecast coverage](screen-summary.json) · [Full decision receipts](screen-games.jsonl.gz)

When v8 plans to take Longest Road and the earlier settlement rule strictly prefers a different equally scoring edge, this player plays out both alternatives before deciding. Four independent worlds are reconstructed from the acting player's observation. Both branches of each world begin with exactly the same sampled resource holdings, hidden development cards, board, and future dice and theft draws. Ordinary v8 plays every seat in the search. A branch stops at the opening of the focal player's fifth later turn, twenty table turns after the initial decision, or at the first native winner. [Public player](rollout.py) · [Registered protocol](PROTOCOL.md)

A finished branch scores +10 for a focal win and −10 for a rival win. A still-running branch scores the player's visible victory points minus those of the strongest visible rival. The alternative edge needs an average improvement of at least half a point across all four matched worlds. A tie or incomplete reconstruction keeps the ordinary road. The first qualifying disagreement consumes the search for that game. Each real game continues through a simulator winner. The actual players at the mixed tables include two specialists; the forecast uses three ordinary v8 opponents. The sampled policies start from newly initialized decision memories at the reconstructed public position. [Frozen sources, stock gameplay and schedules](freeze.json) · [Source evidence for choosing the search horizon](../horizon/PROTOCOL.md)

The world builder enforces the acting player's known hand, board, public counts and exactly ordered legal menu. It samples compatible rival resources and hidden development faces using public constraints. Later offers proceed normally. The per-world receipt records the fifth-turn score, terminal status, focal award, whether the named settlement was reached, the public observation digest and a digest of the sampled world shared across the branches. All four seeds derive from the same public observation separately from the future tape used by the actual game. [Previously published reconstruction](../../army-purchase-continuations/candidate.py)

## Whole games and the missed rival response

The peer field tied 3/16. In the mixed field the search player won 6/16 and stock 7/16. Across both fields the difference was −3.13 percentage points, with a 95% paired seat- and field-stratified interval of −9.38 to 0.00 and one-sided exact sign-test p = 1.00. No losses became wins and one win became a loss. Across the 32 stock games the policy observer counted 138 paid roads before stopping at the first examined disagreement or the game end. Twelve took Longest Road, eleven offered equal edges, and six passed the funding guards. Two produced a strict site-based disagreement. All eight sampled worlds for these two decisions reconstructed both legal actions and completed their checkpoints. The 64-board confirmation threshold was missed. [Independent 32-board panel](screen-games.jsonl.gz)

On mixed board 811361011, seat 1 could use road 7 or 39 on turn 43 to reach six with a trail of five. The search gave road 39 an average advantage of 2.5 forecast points over road 7. The four paired scores (ordinary, alternative) were (−10, −4), (−3, −1), (−3, −1) and (−1, −1). One sampled stock branch lost before the fifth turn, while its alternative was still alive and down four, accounting for six of ten summed points of advantage. None of the four simulated alternative branches had won. The new actor built site 31 on three of the four road-39 projections. On every sampled branch, including those forced to use stock edge 7, the focal player had lost Longest Road at the recorded checkpoint. [All four public worlds and branches](screen-games.jsonl.gz)

Both real branches held the award to the end. After road 39, a rival settled vertex 32 on turn 45, immediately closing the projected settlement 31. Both v8 branches settled 30 on turn 51. Stock also settled 24 on turn 79 and won on turn 95. The alternative lost on turn 77 with seven points. Newly initialized ordinary v8 at the synthetic menu favored road 39 in all four sampled worlds, even before the forced comparison. Its live counterpart proposed 7. The reconstruction checks the current public menu and pieces, but policy memory, sampled future holdings and differences between the modeled opponents and actual specialists can still change subsequent play.

The other fresh comparison, board 811361009, kept stock road 22. For road 47 the forecast average was 4.5 points lower, driven by two early rival wins. The actual stock branch lost on turn 60. This case verifies an unchanged complete trajectory; the other actual road was not played in this panel.

## Four historical positions

All sixteen sampled worlds reproduced their exact public menus, and both arms completed the horizon or ended in a native win. The original game hashes matched their earlier archived branches. Of the four selected games, both stock and search won one. Search gained one stock loss and surrendered one stock win. These known positions informed the proposal and share layouts with the earlier study. [Selected native outcomes and estimates](archive-summary.json) · [Per-world observations](archive-games.jsonl.gz)

| Board | Stock edge | Site edge | Mean site advantage | Search edge | Result relative to stock |
| --- | ---: | ---: | ---: | ---: | --- |
| 811260029 | 34 | 30 | 0.00 | 34 | Kept the loss. All four sampled visible leads tied by direction. |
| 811300029 | 8 | 33 | +2.00 | 33 | Recovered the win. Stock and alternative both settled 1; the alternative eventually regained the award and won. |
| 811300047 | 55 | 61 | +0.25 | 55 | Kept the loss. One of the four projections favored the site road by a point. |
| 811303062 | 13 | 32 | +0.50 | 32 | Lost the stock win. Both settled 27 and lost Longest Road; only stock regained it. |

The private-state horizon study selected among two roads from other futures of the same actual hidden position. Here a deployable player must infer that position, initialize the policies in the simulator, and predict what actual opponents will do. On the lost fresh board the remaining work is to reproduce the incumbent's subsequent decisions and the rival's live threat to site 31 in the forecast. Two eligible fresh decisions leave considerable uncertainty about the frequency and quality of such rankings. [Conditional exact-state study](../horizon/PROTOCOL.md)

## Reproduction

Use the pinned source checkout described in the parent report. The runner verifies the exact world-builder source at revision 8e53e2ef and the earlier v8 competition harness. From the repository root with its dependencies installed:

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-road-continuations/search
.venv/bin/python "$lane/experiment.py" run --stage archive --workers 2
.venv/bin/python "$lane/experiment.py" run --stage screen --workers 2
.venv/bin/python "$lane/experiment.py" check --stage archive
.venv/bin/python "$lane/experiment.py" replay --stage screen
```

The native archive check compares the full terminal score, turn, winner and action hash with the formerly published branches. Every journal verifies the sampled world count, reconstruction coverage, decision margin, stopping turn, paired fields and schedule. The replay mode regenerates a representative complete matched row.
