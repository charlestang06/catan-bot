# Can a championship finish forecast identify danger in v8 games?

Before scoring the simulator, fit the two fixed models from the [championship audit](championship/METHOD.md) on all 105 human games. Predict from each rival's publicly visible score, and then from score plus unplayed development-card count. Use exactly the original score buckets and smoothing. Freeze both models before applying them to the 64 stock simulation traces from the [end-turn audit](agent/PROTOCOL.md). No simulator outcomes are used for fitting.

At each focal end turn, estimate the chance of any rival winning before the focal player's next own turn as one minus the product of the three predicted survival probabilities. This approximation holds each rival's public features constant until their turn. Report Brier error, mean predicted danger and observed frequency across all end turns and those with at least one rival showing seven points. In the losses, report how often the eventual winner ranks highest by each rival's own predicted turn-start win probability. Split credit equally across ties. Compare to picking the highest visible score. Use a paired whole-board bootstrap for the Brier difference. The experiment measures how far a human-derived signal travels across player pools and turn boundaries. It does not select actions.

## Separate test of a robber choice

After the transfer result and before inspecting any of these robber outcomes, reserve assignments 385–512 for a 128-board paired screen. Use the human-fitted score-and-card model, the original v8 hex and the original tape. Redirect the first robbery in a game only if a different rival is the unique highest-risk rival, holds resources, is a legal victim on that very hex, has estimated risk of at least 10%, and exceeds the stock victim's risk by at least five percentage points. After one changed victim, return to normal v8. This isolates the effect of stealing one card from a different player while holding the production block fixed. Check disagreements, causal wins gained and lost, target outcomes and coverage by lineup on the full paired panel. The two thresholds are initial research choices. The separate public-leader screen uses other assignments.

## Prediction results

| Frozen human model on v8 positions | All 1,034 end turns | 214 end turns with a rival showing seven or more |
| --- | ---: | ---: |
| Observed rival wins before the next focal turn | 41 (3.97%) | 39 (18.22%) |
| Average predicted risk, points alone | 4.07% | 15.98% |
| Average predicted risk, points and cards | 3.27% | 14.38% |
| Brier error, points alone | 0.02814 | 0.12598 |
| Brier error, points and cards | 0.02654 | 0.11930 |

Adding card count lowered Brier error by 0.00160 overall (paired 95% whole-board interval −0.00293 to −0.00023). It still underestimated how often late tables ended. On the 41 actual losses the card-aware model ranked the winning rival first for 30.0 credits, splitting credit equally for ties. Visible points alone earned 26.5. An additional comparison using the released robber policy's existing threat term, which also includes held development cards, earned 28.5. Among the 39 late losses the respective credits were 28.0, 25.5, and 27.5. These are comparisons of rival rankings. The production robber policy also prices the stolen card and the blocked hex. [Per-panel estimates](transfer-results.json) · [Transfer calculation](transfer.py) · [Stock threat and robber valuation](../../../src/colonist_rl/planner/robber_policy.py)

The simulator gives exact public scores at decision time. The championship model uses the last named road-award holder because the export can omit an award becoming neutral. Each human game supplied many correlated turns, and the simulator panel includes multiple turns per board. The uncertainty interval resamples the 64 simulator boards and treats the fitted human model as fixed. [Held-out human results and award uncertainty](championship/README.md)

## What happened when the model chose a victim

In the separate 128-board screen there were 593 focal robber moves. Eleven games triggered the same-hex override, four against v8 peers and seven against mixed opponents. In seven of those eleven games the new target was the eventual winner under stock, compared with one for the original victim. Both policies nevertheless won **44/128**, with the same focal win or loss on every board. Only one game changed which opponent won. The target won before v8's next turn in one of eleven games under either policy. There were 18/64 focal wins in the peer field and 26/64 in the mixed field for each policy. The zero-width paired bootstrap interval reflects the absence of focal flips in this archive. With only eleven changed decisions it gives little information about future effect sizes. [Matched board outcomes](agent/human-screen.json) · [Public-only implementation](agent/human_screen.py)

From the repository root, set `PYTHONPATH=src:.`. Run `.venv/bin/python docs/experiments/v8-mid-late-priorities/transfer.py check` to verify the forecast metrics and `.venv/bin/python docs/experiments/v8-mid-late-priorities/agent/human_screen.py check` to rescore the paired games. Each accepts `run` to regenerate its results.
