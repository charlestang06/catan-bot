(experiment-results)=
# What we have tested

Start with the decision you want to improve. Each study links its conclusion to the rules, opponents, and game records behind it. The [evaluation guide](method.md) explains how to read a matched comparison.

(early-studies)=
## Can the bot reach the sites it plans to build on?

The [rule-based planner (V8)](v8.md) can aim a road at a specific settlement site. A study tested a policy that selected roads toward a target build. The bot reached more of those builds, and both policies won the same number of games. A better opening production forecast also left wins unchanged in its test. These are examples of a useful intermediate measure improving while the full-game result stayed the same. {repo}`Road study <docs/experiments/destination-policy-promotion-2026-12-03/RESULT.md>` · {repo}`Opening forecast study <docs/experiments/hexn-reproduction/OPENING-REPAIR.md>`

(v9-add-room-to-negotiate)=
## Do more offers help the bot build?

The [learned-score planner (V9)](v9.md) won more often when it could submit several offers in a turn. A follow-up tried cheaper opening prices and paid fewer cards per card acquired. Its win-rate effect remained uncertain. {repo}`Multi-offer study <docs/experiments/dynamic-market-arena/README.md>` · {repo}`Negotiated pricing study <docs/experiments/negotiated-pricing/README.md>`

(v10-release)=
### Trying a series of prices

The [price-ladder bot (V10)](v10.md) tries a better price first and can change the price or the group it asks. The released ladder increased wins in its matched test against the V9 planner. In a later screen, estimating opponents' hands made offers faster to evaluate and did not meet the requirement to advance on wins. [Release qualification](https://github.com/charlestang06/colonist-rl/blob/v10.0.0/docs/experiments/v10-strength/QUALIFICATION.md) · [Hand forecast screen](https://github.com/charlestang06/colonist-rl/blob/v10.0.0/docs/experiments/v10-pr34-compare/REPORT.md)

(v10-on-main-adapt-prices-to-opponents)=
### Adapting prices to each opponent

A personalized ladder adjusts to how each opponent has responded. Its small simulator comparison was inconclusive on wins. Archived human replies also gave limited coverage of the premium prices the policy was designed to evaluate. {repo}`Personalized pricing decision and results <docs/experiments/DECISION-LOG.md>`

(recorded-v9-pricing-decisions)=
### A recorded trade

On one recorded turn, the direct trader offered wheat and ore for brick. The negotiated trader tested ore alone and found a willing partner. The buyer kept its wheat and could still build a road. The matched games measure whether that pricing policy wins more often. {repo}`Recorded positions and replay commands <docs/experiments/negotiated-pricing/positions/README.md>`

## What transfers from training to a new table?

The early learning pilot established a baseline for learning from examples and simulated games. Later studies found that self-play gains depended on the opponents and that teaching whole turns helped in one field. The [reinforcement learning guide](reinforcement-learning.md) explains the failure modes and how they shaped later designs. {repo}`Early learning pilot <docs/learning-pilot-2026-11-04.md>` · {repo}`Neural policy results <docs/neural-policy-results.md>`

(external-opponents)=
## How does the bot play against other projects?

The [external benchmark](sota.md) compares the [Compact256 search player (V12)](v12.md) and the [counteroffer bot (V11)](v11.md) with pinned external agents. Earlier tests compared the released price ladder with AlphaBot, Lanzenbrecher, and Dobre. These earlier tests used different referees and opponent search budgets. {repo}`Earlier external benchmark <docs/experiments/v10-external-benchmarks/REPORT.md>`

## Reproduction inputs

Use the [manifest and cache workflow](method.md#from-manifest-to-result) to run a comparison. The {repo}`AlphaBot confirmation manifest <docs/experiments/v10-external-benchmarks/alphabot/confirmation.manifest.json>` shows how one study freezes its inputs. The {repo}`dataset index <datasets/README.md>` describes the gameplay and decision records used in separate studies.

See the [evidence notes](evidence.md) for selected results and the [repository archive](archive.md) for the full reports.
