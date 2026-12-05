# How the agent thinks

The policy chooses one legal action at a time. It gets a new view whenever the engine advances.

<div class="pipeline" aria-label="Decision pipeline">
  <div><small>Observe</small><p>Read the board, public events, own hand, and legal moves.</p></div>
  <div><small>Choose</small><p>Route the decision to the opening, economic, market, or tactical policy.</p></div>
  <div><small>Apply and repeat</small><p>The engine validates the action and returns an updated view.</p></div>
</div>

## The observation boundary

The engine keeps the complete state so it can enforce the rules. A player gets an immutable, seat-specific observation. Public actions can narrow the possibilities for rival hands. A public trade reveals an exchange, while a hidden steal leaves uncertainty about which resource changed hands. Evaluation-only native opponents can have privileged access and are labeled as such. [Simulator](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/simulator.py) · [Beliefs](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/beliefs.py)

## The V10 player on main

V10 keeps V9’s opening, spending, robber, incoming-trade and discard policies. Its main change is how it makes offers. An offer can ask for two cards in return for one. If it fails, the ladder can change the price or audience, and the last invitation can use a direct price when available. The individualized ladder uses each opponent’s settled trades and explicit refusals. Silence on a group offer leaves that opponent’s response unknown. Select `v10-ladder` for the plain release policy. [Price ladder source](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/v10_market.py)

## One policy, several kinds of decisions

| Situation | What V9 weighs |
|---|---|
| Opening placement | A graph neural network ranks legal settlement sites. Board connectivity matters because a site touches several hexes and roads link intersections. |
| After rolling | Protect an available proven finish. Otherwise weigh outgoing offers, purchases, bank trades, or holding cards for a stronger future action. |
| Incoming offer | Compare economic benefit for the two sides and veto a deal that enables a proven opponent win. |
| Outgoing offer | Choose a price and audience around a purchase, process replies, then reevaluate with the updated hand. |
| Tactical decision | Use phase-specific rules for actions such as discarding or choosing where to move the robber. |

[Policy implementation](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/planner/v9.py) · [Outgoing trade policy](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/dynamic_trade_policy.py)

## When the policy looks ahead

For eligible spending decisions, V9 compares candidate actions on 12 shared sampled futures extending five own turns. If one branch gets lucky dice, the other branch faces the same sampled dice too. A candidate must clear an improvement margin to override the proposed action. The model's estimates and the simulation's choices both affect the outcome.

Production dynamic V9 can submit up to three offers, invite up to three players per offer, and exchange up to two cards on each side. Each accepted offer settles with one partner. Once the cards move, the player can reconsider whether to build or trade again. [Market study](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/dynamic-market-arena/README.md)

## How learning fits in

The V9 hybrid uses trained components for specific decisions alongside explicit rules and search. The separate recurrent PPO learner trains a policy from simulated experience. The four-player end-to-end graph experiments learn from demonstrations and self-play, including opening, purchase and trade choices. An improvement in reproducing a teacher's action or predicting future resources is an intermediate result. Strength comes from complete games on independent boards. [Learning protocol](https://github.com/charlestang06/colonist-rl/blob/main/docs/learning-protocol.md) · [Training history](https://github.com/charlestang06/colonist-rl/blob/main/docs/training-history-through-checkpoint08.md)
