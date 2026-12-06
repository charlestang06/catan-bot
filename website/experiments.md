# Experiment results

## Early studies

| Question | Result |
| --- | --- |
| Can the agent learn from examples and simulated games? | The early work established a learning baseline. Later lookahead tests sometimes ran out of time before gameplay. {repo}`Learning pilot <docs/learning-pilot-2026-11-04.md>` |
| Does aiming a road at a specific build help? | Target purchases rose from 22 to 54 in 128 assignments. Both policies won 50. {repo}`Road study <docs/experiments/destination-policy-promotion-2026-12-03/RESULT.md>` |
| Do better opening forecasts win more games? | Production error fell from 3.64 to 0.59 cards per resource per 36 rolls. Both openers won 33/128 against V8. {repo}`Opening forecast <docs/experiments/hexn-reproduction/OPENING-REPAIR.md>` |

## V9 · Add room to negotiate

Multi-offer V9 won **186/512** games versus **160/512** for single-offer V9, a paired gain of **5.08 percentage points** (95% interval +0.39 to +9.77). The effect varied with the opponents. A follow-up that tried cheaper opening prices reduced cards paid per card acquired from 1.25 to 1.19. It won **198/512** versus **186/512** for direct pricing, with a paired interval of −0.59 to +5.27 points. Negotiated pricing remains optional in this checkout. {repo}`Dynamic market <docs/experiments/dynamic-market-arena/README.md>` · {repo}`Negotiated pricing <docs/experiments/negotiated-pricing/README.md>`

## V10 release

The published ladder tries prices in sequence. On 192 held-out boards, four seats per board gave 768 matched assignments per policy.

| Policy | Wins | Win rate |
| --- | ---: | ---: |
| Pinned V9 | 254/768 | 33.07% |
| V10 plain ladder | 335/768 | 43.62% |

The paired gain was 10.55 percentage points (95% interval +6.77 to +14.19). All 1,536 games resolved.

A separate forecast-hand variant reduced outgoing-offer p95 latency from 35.52 to 22.06 ms in its screen and missed its win advancement criterion. [Qualification](https://github.com/charlestang06/colonist-rl/blob/v10.0.0/docs/experiments/v10-strength/QUALIFICATION.md) · [Forecast study](https://github.com/charlestang06/colonist-rl/blob/v10.0.0/docs/experiments/v10-pr34-compare/REPORT.md)

## V10 on main · Adapt prices to opponents

The individualized ladder is the default on main. In its 60-assignment simulated comparison it won 27 games versus 28 for the plain ladder, with a paired 95% interval of −10.00 to +6.67 points. On 240 held-out human replies, table-wide feedback improved prediction more than per-recipient feedback. Only one verified one-for-two offer was available, so whether adaptation improves wins against people remains open. [Personalized pricing study](https://github.com/charlestang06/colonist-rl/blob/5bee08b0d229591449f304374b8248bdb6150ee3/docs/experiments/v10-opponent-ladder/REPORT.md)

## External opponents

Frozen plain V10 won 29 of 32 games when facing three AlphaBots. In the reverse matchup, one AlphaBot won 1 of 32 against three V10s. This panel used AlphaBot’s native Rust referee, with a reduced trade menu and full-state search for AlphaBot. Separate Lanzenbrecher and Dobre pilots used two boards each. All 96 games across the three matchups resolved. These comparisons do not establish a general ranking across rules, search budgets, and opponents. {repo}`External benchmark report <docs/experiments/v10-external-benchmarks/REPORT.md>`

## Recorded V9 pricing decisions

These are two development positions from the optional negotiated-pricing study. Both pricing policies were evaluated from the original turn owner's observation with the same opponent policies.

| Board, turn | Direct price | Negotiated opening price |
| --- | --- | --- |
| 497620000, 30 | Seat 3 accepted wheat and ore for brick. | Seat 2 accepted ore for brick. The buyer kept its wheat and could still build a road. With one offer left, it opened at the two-card price. |
| 497620001, 46 | Seat 1 accepted wood and brick for wheat, funding a city. | The same price settled. In separate probes, seat 1 refused each of the four legal one-card payments. |

{repo}`Replay receipts and reproduction commands <docs/experiments/negotiated-pricing/positions/README.md>`

See [Evaluation and training](method.md) for how the comparisons are run.

## Reproduction inputs

Start with [the manifest and cache workflow](method.md#from-manifest-to-result). For the external field, compare the {repo}`AlphaBot confirmation manifest <docs/experiments/v10-external-benchmarks/alphabot/confirmation.manifest.json>` with the {repo}`Lanzenbrecher integration README <integrations/lanzenbrecher/README.md>`. The {repo}`dataset index <datasets/README.md>` leads to the STAC gameplay and decision corpora used in separate studies.
