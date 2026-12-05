# What the experiments taught us

The project moved from learning basic play to testing where targeted changes actually win more games.

## November · Make a playable baseline

Early work separated the game engine, observations, legal actions, and policies so the same player could be tested on frozen boards. Researchers tried warm-starting a learner from examples, training it with self-play, improving value estimates, and simulating public futures. Several lookahead approaches hit runtime limits or failed to improve wins. [Learning pilot](https://github.com/charlestang06/colonist-rl/blob/main/docs/learning-pilot-2026-11-04.md) · [Decision log](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/DECISION-LOG.md)

## December · Improve decisions around the board

Targeting a specific destination helped roads lead to purchases. The promoted road policy converted 54 first roads into target purchases versus 22 before the change, across 128 matched assignments. Both policies won 50. In the opening experiments, self-supervised learning improved resource production forecasts from 3.64 to 0.59 cards of error per resource per 36 rolls, while both openers won 33 of 128 against V8. These studies show how a measurable improvement in a particular decision can coexist with a tie over whole games. [Road study](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/destination-policy-promotion-2026-12-03/RESULT.md) · [Opening forecast](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/hexn-reproduction/OPENING-REPAIR.md)

## V9 · Add room to negotiate

Multi-offer V9 won **186/512** games versus **160/512** for single-offer V9, a paired gain of **5.08 percentage points** (95% interval +0.39 to +9.77). The effect varied with the opponents. A follow-up that tried cheaper opening prices reduced cards paid per card acquired from 1.25 to 1.19. It won **198/512** versus **186/512** for direct pricing, with a paired interval of −0.59 to +5.27 points. Negotiated pricing remains optional in this checkout. [Dynamic market](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/dynamic-market-arena/README.md) · [Negotiated pricing](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/negotiated-pricing/README.md)

## V10 · Test the price ladder

The published ladder tries prices in sequence. On 192 held-out boards, four seats per board gave 768 matched assignments per policy.

<figure>
  <div class="bar-row"><span>Pinned V9</span><span class="bar-track" aria-hidden="true"><span class="bar-fill" style="--size:33.07%"></span></span><strong>254/768</strong></div>
  <div class="bar-row"><span>V10 ladder</span><span class="bar-track" aria-hidden="true"><span class="bar-fill" style="--size:43.62%"></span></span><strong>335/768</strong></div>
  <figcaption>Win share on the V10 qualification panel. The paired gain was 10.55 percentage points (95% interval +6.77 to +14.19).</figcaption>
</figure>

A separate forecast-hand variant reduced outgoing-offer p95 latency from 35.52 to 22.06 ms in its screen and missed its win advancement criterion. [Qualification](https://github.com/charlestang06/colonist-rl/blob/v10.0.0/docs/experiments/v10-strength/QUALIFICATION.md) · [Forecast study](https://github.com/charlestang06/colonist-rl/blob/v10.0.0/docs/experiments/v10-pr34-compare/REPORT.md)

## V10 on main · Adapt prices to opponents

The individualized ladder is the default on main. In its 60-assignment simulated comparison it won 27 games versus 28 for the plain ladder, with a paired 95% interval of −10.00 to +6.67 points. On 240 held-out human replies, table-wide feedback improved prediction more than per-recipient feedback. Only one verified one-for-two offer was available, so whether adaptation improves wins against people remains open. [Personalized pricing study](https://github.com/charlestang06/colonist-rl/blob/5bee08b0d229591449f304374b8248bdb6150ee3/docs/experiments/v10-opponent-ladder/REPORT.md)

## External opponents

Frozen plain V10 won 29 of 32 games when facing three AlphaBots. In the reverse matchup, one AlphaBot won 1 of 32 against three V10s. This panel used AlphaBot’s native Rust referee, with a reduced trade menu and full-state search for AlphaBot. Separate Lanzenbrecher and Dobre pilots used two boards each. All 96 games across the three matchups resolved. These comparisons do not establish a general ranking across rules, search budgets, and opponents. [External benchmark report](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/v10-external-benchmarks/REPORT.md)

## Compact play

V11 is a separate on-device research line that studies smaller models for openings, ordinary decisions, and trading. The local research summary reports a **+14.32-point** paired gain over V10 in its incumbent panel (95% interval +10.59 to +18.14). In a separate production-market matchup against three original Lanzenbrecher opponents, V11 won **8/48** assignments and V10 won **12/48**. On Apple M3, the installed V11 recorded p95 latencies of 34.7 ms for ordinary decisions and 15.3 ms for openings. The local study and install-specific artifacts live under `docs/experiments/v11-compact-policy/` and `runs/v11-compact-policy-20261204/` when present in the research workspace.

## Read a result in context

Match each challenger with its control on the same board, seat, opponent lineup and chance streams. Count assignments won only by the challenger and those won only by the control. The difference divided by the number of pairs is the paired win-rate change. When four seats share a board, resample whole boards for a bootstrap interval. Record unresolved games and latency alongside wins.

The original neural checkpoint evaluator uses a separate single-offer game. Production-market neural comparisons use the shared runner with frozen checkpoints that satisfy its lineage checks. Keep the historical numbers with their original rules and seed cohorts. [Shared research protocol](https://github.com/charlestang06/colonist-rl/blob/main/docs/v9-research.md) · [Experiment index](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/README.md)
