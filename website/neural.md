(experimental-neural-policy)=
# The experimental neural bot

This experimental player uses learned models throughout a game. It still receives the same [seat view and legal choices](concepts.md#what-the-agent-sees) as other participants. A pretrained model scores opening placements and ordinary moves. The project's own graph model uses the board's connections to help choose discards, player offers, replies, and trading partners.

## What the model learns from a turn

Suppose it needs brick to build a settlement and can spare an ore. The offer, the chosen partner, and the build are separate decisions. The turn-credit experiment assigned training feedback to decisions within a turn. That helps frame a question the [self-play guide](reinforcement-learning.md) explores in more detail. Which earlier action created the chance to score?

## Where it worked

The released experimental checkpoint beat the [price-ladder bot (V10)](v10.md) in one matched opponent field and trailed the [experimental V11 bot](v11.md) in another. These tests took place after checkpoint selection. The reserved joint confirmation did not run. {repo}`Matched results, timing, and limits <docs/neural-policy-results.md>`

## Run or inspect it

The simulator selector is `neural-turn-credit-experimental`. Use the installation guide for the CPU model prerequisites. The [manifest example](method.md#from-manifest-to-result) shows how to connect the policy to the shared multi-offer runner. {repo}`Install and run the neural policy <docs/neural-policy.md>`

{repo}`Neural policy interface <src/colonist_rl/neural_policy/actor.py::NeuralPolicy>` · {repo}`Observation encoder <src/colonist_rl/neural_policy/observations.py>`
