# Funding scoring builds in the default planner

On December 3, 2026, the project owner approved the funding policy as the default after it increased final tournament VP and improved average placement on the held-out panel. `PlannerPolicy()` selects v6. Use `PlannerPolicy(funding=False)` to run the previous v5 opening, early city saving, robber and spending policy.

## What changed

During ordinary post-roll decisions at 3–8 VP, the planner compares a proposed paid road, bank or port trade, development-card purchase, or end of turn with a route that earns a point this turn. If the existing spend already funds a point, it keeps it. If a different legal sequence scores, it takes the first action and checks each subsequent step against the current turn's legal moves. Its winning-turn solver still gets first access to a certain finish.

When it cannot score immediately, the planner can save its cards. It forecasts production through the next own turn on 24 fixed, sampled dice paths, once with the spend and once without it. Readiness uses only the first round of each path, which contains four two-dice rolls. It passes if saving funds a scoring build in at least 15 scenarios and improves the count by at least eight. It excludes settlement sites a rival can claim. It skips saving when the hand exceeds the discard threshold or a rival has at least eight public VP. It also protects a development purchase after playing at least two Knights while still chasing Largest Army.

## Results

The experiment froze ordinary v5 at `b1e1e6b1`. Both policies played all four seats on 96 boards against two lineups, for **768 pairs and 1,536 terminal outcomes**. One lineup used heuristic, ore–wheat–sheep and port opponents. The other used three ordinary v5 planners. Each pair shared board, focal seat, opponent lineup, deck order, and keyed dice and theft randomness. [Original score journal](scores.jsonl.gz)

| Result | Ordinary v5 | Funding | Paired difference [95% interval] |
| --- | ---: | ---: | ---: |
| Wins | 281/768 | 290/768 | +1.17 percentage points [−0.91, +3.26] |
| Mean tournament VP | 7.605 | 7.720 | +0.115 [+0.048, +0.181] |
| Mean place, lower is better | 2.162 | 2.122 | −0.040 [−0.076, −0.004] |
| Mean share of table VP | 27.71% | 28.01% | +0.30 percentage points [+0.08, +0.52] |
| Second-place credit | 26.00% | 26.67% | +0.67 percentage points [−1.56, +2.99] |

Funding won 188 games versus 178 against the hybrid lineup and 102 versus 103 against v5 peers. On the 444 assignments where both policies lost, it scored 6.221 VP versus 6.088, a gain of 0.133 [0.050, 0.215]. It finished higher on 56, lower on 36 and level on 352. [Archived result values](archived-results.json)

The prespecified VP test required a positive lower 95% bound and passed. The historical win gate required a gain of at least three percentage points and a positive lower bound, positive gains in both halves and a maximum five-point loss on either lineup before advancing to a mixed-specialist test. Funding missed the first two requirements. The project owner's later release decision used the demonstrated VP improvement and the secondary placement result. The measured win gain remains uncertain.

## Verify the scores

From the repository root, run `python docs/experiments/funding-default/score.py` in the project's NumPy environment. The script checks the compressed journal against its archived SHA-256 digest, checks every board, seat and opponent assignment, and independently recomputes each reported mean and interval against the archived analysis. It reads final scores for all four seats, including hidden VP cards, caps each score at ten, and assigns first place to the declared winner. Tied losers split the occupied places equally. For example, two players tied for second each receive half a second, half a third and a mean place of 2.5. Intervals use 20,000 paired whole-board bootstrap samples with seed 20261203. [Scoring script](score.py) · [Reference values and checksums](archived-results.json)

## Verify the release against the experiment

The shipping v6 and its v5 opt-out each reproduced the corresponding frozen policy on the first, middle and final sampled board, in all four seats against each lineup. These 48 games matched on all 13,475 action and offer events, all 3,281 dice rolls, every winner and every player's final VP. The two policies took different paths on eight of the 24 matched assignments. Both also completed the two forced winning sequences, including a city and bank trade leading to Longest Road. The receipt records the source and journal checksums for both implementations. [Verification receipt](native-parity.json) · [Full event histories](native-traces.jsonl.gz)
