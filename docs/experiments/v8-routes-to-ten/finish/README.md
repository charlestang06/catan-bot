# Which card and port sequences can v8 convert to ten?

On 96 new boards, released v8, the earlier Year of Plenty search, and the broader card search all won the same **32 games**. The new rule inspected 24 post-roll decisions across 18 boards. Five decisions already had a protected stock finish. The other decisions yielded no guaranteed card finish within the search budget. Stock and both alternatives produced identical full action and offer traces on this panel. The three actors each won 10/48 against three v8 peers and 22/48 against v8 and the two specialists. With zero changed focal outcomes on 96 distinct fresh boards, the one-sided exact 95% upper bound on the chance that a comparable assignment flips is 3.07%, assuming independent assignments. [Fresh results](fresh-summary.json) · [Board journal](fresh-boards.jsonl.gz)

On a separate 96 archived physical boards, all three agents won 26 games. Every baseline game matched its recorded trace. The previous card rule advanced one existing win by a full rotation. The broader policy found a new Knight route to a win that stock already achieved on the same turn. Neither primary panel produced a winner change beyond the previous rule, so the 96 independent confirmation boards in domain 811251 stayed reserved. [Archived panel](archive-summary.json) · [Verified journal](archive-boards.jsonl.gz)

| Cohort | Boards | Eligible broader card decisions / boards | Stock wins | Previous Plenty | Broader search |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh matched assignments | 96 | 24 / 18 | 32 | 32 | 32 |
| Separate archive slice | 96 | 35 / 26 | 26 | 26 | 26 |
| Additional archived losses ending on nine | 30 | 17 / 12 | 0 | 2 | 2 |
| Original regression board | 1 | 1 / 1 | 0 | 1 | 1 |

## Natural changes in the winner or the time to ten

The additional 30 boards were selected using stock's terminal result to test whether any of its nine-point losses had a missed finish. Two turned into immediate wins, one against three v8 peers and one in the mixed field. Both were available to the previous Year of Plenty agent. Combining the three disjoint checked journals covers all 48 stock losses ending at nine in the historical 512 games. The original 96-board sample included ten of those losses and converted one. The new 96-board archive slice contained eight of them and converted zero. The remaining 30 converted twice. The resulting 3/48 describes this specific stock-loser cohort; it does not give the unconditional win-rate difference. [Selection](NEAR-MISSES.md) · [Results](near-miss-summary.json) · [Board journal](near-miss-boards.jsonl.gz)

- **Fresh evidence for two roads over an immediate settlement.** On mixed board 999342345, seat 0 had eight points, one wood, one brick, one sheep and four wheat. Stock built settlement 21, took two ore with Year of Plenty, ended the turn and lost to seat 2 on turn 84. On turn 74 the alternative took two brick, built road 25, exchanged four wheat for wood and built road 19 to secure Longest Road and win.
- **A port converted surplus sheep into the winning wood.** On peer board 999342506, seat 1 had nine points, six sheep and one ore. Stock took brick and wheat, bought a development card, traded once and built road 64. Seat 0 won on turn 74. The alternative chose two brick on turn 71, then twice traded three sheep for wood, placing road 57 and road 58 to take the award.
- **An earlier finish can matter without changing the eventual winner.** On archived peer board 999342228, from eight points stock took two ore and won on turn 84. On turn 80 the previous and broader rules took wood and brick, built road 40, traded four wheat for another wood and built road 41 to claim Longest Road.
- **Largest Army and settlement in one turn.** On archived peer board 999342274, seat 1 had seven points and the hand for settlement 33. The new agent played the Knight, took Largest Army, moved the robber without a victim and built settlement 33. Stock built the same settlement first, then played the Knight and won by claiming Army immediately on turn 75. [Both branches on all five natural card turns](natural-cases.json)

## Independent frequency of the original Year of Plenty rule

After documenting the three archived rescues, we froze a new 128-board test specifically for the earlier card search. All 128 layouts were new relative to the 4,493 registered layouts at the baseline. Stock and the original rule won the same **36/128** games, with 14/64 wins against peers and 22/64 in the mixed field. Eight boards offered a playable card at seven through nine points, on eight turns and ten decision menus. One of those boards was in the peer field and seven were in the mixed field. The original rule found zero proofs, completed zero earlier wins and changed zero full action or offer traces. The exact two-sided 95% interval for a winner change is 0 to 2.84% per comparable board, with a one-sided upper bound of **2.31%**. The three real rescues establish that the sequence can win. Its overall win-rate contribution has yet to show up on an independent panel. [Separate prespecified design](PRIOR-FREQUENCY.md) · [Frozen schedule and source hashes](prior-frequency-freeze.json) · [All outcomes and confidence bounds](prior-frequency-summary.json) · [128-board journal](prior-frequency-boards.jsonl.gz)

## What tournament winners played

In 105 Season 35 Division 1 championship games, 17 winners played Monopoly on their final turn. All 17 played it after rolling and before their last publicly recorded point. **Fifteen of the 17 then used a bank or port exchange before their final public score.** Five of 13 Year of Plenty plays and six of 16 Knight plays had such an exchange after the card. Four winners claimed Largest Army with a Knight and then scored again. These are observed sequences. A supplied private inventory or the alternatives declined by the human would be needed to attribute the win to a particular card choice. [Event counts and examples](championship.json) · [Counting script](championship.py)

One winner started at eight visible points, played Monopoly, exchanged six wood for brick and sheep, and settled. The public replay does not identify the resource called with Monopoly. Another started at five visible, played a Knight, took Largest Army, stole from a rival, exchanged wood, brick and sheep for three ore, then upgraded a city. The city and Army examples motivated searching through the forced robber move and later exchanges. [Monopoly and settlement](https://twosheep.io/replay/-NrpPa-bIkxIsZkWbC3W) · [Knight, Army and city](https://twosheep.io/replay/-Npq15030-hYUphBBN64)

## What the candidate knows

The player can act from six through nine known points on its own rolled turn. It protects stock's existing immediate, paid and Road Building wins, followed by the older Year of Plenty proof. It then projects the effects of three cards.

- **Year of Plenty.** Every legal resource pair supplies bank evidence. If the menu offers two wheat, at least two wheat are present before playing, even when the player takes two different cards. Take the highest request per resource across alternatives and update the bounds after choosing a pair.
- **Monopoly.** For each resource, intersect bank availability from the legal menu with the accounting implied by the player's own hand, all four public hand sizes and conservative resource bounds from observed events. The total supply minus the focal hand and the maximum possible bank stock gives a guaranteed minimum haul. Use that minimum even when the actual draw could be larger. No expected hand or sampled private cards enter the proof.
- **Knight.** A Knight that publicly secures Largest Army adds two points. The new route must remain funded when the mandatory robber move steals nothing. During execution the ordinary policy chooses a legal robber placement and then returns to the certified suffix.

The search asks which exact city, settlement or road to build next and finds the exchanges to pay for it using the current ports. It re-evaluates costs and geometry after each build, limits the suffix to five paid steps, and examines at most 192 possible build targets per card choice. The deterministic funding routine chooses one donor order. Different funding choices, buying and drawing a hidden point card, playing before the roll or taking a chance on a Monopoly haul can all produce finishes outside this search. [Candidate](cards.py) · [Frozen comparison design](PROTOCOL.md)

On the original archived board 999342111, both card policies again took two ore, exchanged three wood for wheat and three wood for ore, and upgraded settlement 23. The simulator ended the game on turn 85. Stock lost on turn 86. This board is a regression example, excluded from the new panels. [Exact native actions](motivating-boards.jsonl.gz)

Two constructed native checks used a recorded board with controlled old cards and holdings. A seven-point actor took Largest Army, moved its robber to a hex with no victim, exchanged four wheat for ore and upgraded city site 2 to win. A nine-point actor had six wheat and a guaranteed four ore available from Monopoly. Declaring ore and upgrading the same city site won. Masking all public rival resource bounds while retaining the public totals removed that Monopoly proof. A separate end-to-end policy replay on each constructed turn gave stock and the challenger the same win. On the Monopoly turn, both chose brick, exchanged wheat for wood and built the award road. The ore route is an additional valid plan. The controlled comparisons omit domestic offers. These examples test mechanics. [Native checks and menu-evidence regression](witnesses.json) · [Fixture construction and replay](witnesses.py)

A further 24 constructed versions of that Monopoly position varied the focal hand between one and two wheat, with two or three ore held by one rival and four or six wood, brick or sheep held by another. Stock and the broader agent made identical moves across the whole grid. Both won 12 of the 24 turns and the search supplied an explicit proof for exactly those twelve. These are controlled variations of one board. [All conditions and play traces](constructed-grid.json.gz) · [Setup and comparison](constructed_grid.py)

## Human legal menus and search cost

Across the 12 STAC league games, 345 of 1,597 normal own post-roll snapshots contained six to nine known points. Fourteen snapshots across five games had an eligible card. Eight exposed Monopoly, four a Knight able to take Army and four Year of Plenty. Two decisions offered two of those cards. The humans played a development card in six of the 14 decisions (one Monopoly, two Knights and three Years of Plenty); the other eight produced another play or an end turn. The search found no guarantee in any of them. All the eligible human examples were at six or seven known points. The logs establish what was played; they do not show a counterfactual winner. [Actual actions and candidate decisions](human-menus.json)

Across the eight STAC menus with a playable Monopoly, a further check tried each of the five public declarations at every payout between its conservative lower and upper bounds. It conditioned the bank on each hypothetical payout and ran the same five-step search. None of the 40 resource choices produced a supported route at any tested amount. The one human who played Monopoly in this group called ore from seven points, received three ore and then ended the turn. These hands illustrate why the card may have value over several turns even when it cannot produce ten immediately. [Per-resource payout bounds and observed haul](monopoly-thresholds.json) · [Threshold experiment](monopoly_thresholds.py)

With the stock action already computed, across the 14 eligible decisions the median of the per-position median CPU times was 1.19 ms for the broader check and 0.004 ms for the old one. The slowest broader check took 215.34 ms CPU. Each individual median uses five alternating evaluations of each policy. These timings include old-proof guards and the previous Year of Plenty search when applicable. The machine was running other experiments, so the measured wall times describe this run. [Per-menu CPU and wall measurements](timings.json)

## What to take forward

Prioritize a gated Year of Plenty finisher in the player. Its three documented stock-loss conversions included one city and two exact two-road award lines, while the broader whole-turn wrapper added no incremental wins on either primary panel. Share the port-funding and route work across equivalent card choices and benchmark the slowest eligible menus before choosing a latency budget. For Monopoly, the championship exchange sequences motivate modeling the distribution of the payout and the position left after the trade, including next-turn benefits. A further intervention should evaluate complete games against ordinary opponents and separately track how often the card was legally available.

## Reproduction

Use the repository interpreter from the repository root.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
lane=docs/experiments/v8-routes-to-ten/finish
.venv/bin/python "$lane/study.py" check
.venv/bin/python "$lane/study.py" replay
.venv/bin/python "$lane/prior_frequency.py" replay
.venv/bin/python "$lane/near_misses.py" replay
.venv/bin/python "$lane/natural_cases.py" check
.venv/bin/python "$lane/championship.py" check
.venv/bin/python "$lane/human.py" check
.venv/bin/python "$lane/monopoly_thresholds.py" check
.venv/bin/python "$lane/witnesses.py" check
.venv/bin/python "$lane/constructed_grid.py" check
```

The stock observer follows released play throughout each complete game while recording the first eligible proof for both arms. A treatment then reruns the common prefix and executes its proof against the simulator's successive legal menus. When both policies choose the same proof on the same turn they share the verified outcome. A proof-free policy returns stock throughout. The journal counts matched policy-board outcomes. The initial registration hashed unrelated, untracked tools. During the first fresh panel the registration switched to checks against the released gameplay sources and packaged weights at `1b6089fc`; the original registrations remain in the manifest. Only the provenance function changed. The driver logic, candidate actions, source schedule, intervention gates, cap and outcome metrics retained their original contents. [Initial and corrected registration](freeze.json) · [Full-game evaluator](study.py)
