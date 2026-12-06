# Experimental neural policy

The turn-credit player chooses opening placements, purchases, roads, discards and domestic trades from the acting seat’s observation. Its graph network evaluates the board and the legal options. The opening and ordinary heads also use a pretrained CPU policy. It can play through the same multi-offer market as V10. Select `neural-turn-credit-experimental` when running the simulator.

| Three opponents | Neural wins | Incumbent wins | Paired difference and 95% interval |
| --- | ---: | ---: | --- |
| Released V10 | 42/128 | 27/128 | +11.72 points (+2.34 to +20.31) |
| Experimental V11 | 26/128 | 45/128 | −14.84 points (−22.66 to −7.03) |

The comparison used two 16-board panels reserved after checkpoint selection, with all four seats on each board. The player’s performance depended on the opponent. Giving its trading decisions more training credit and teaching whole turns helped in some fields. The program ended before the joint confirmation test.

{repo}`Installation and usage <docs/neural-policy.md>` · {repo}`Measured limitations and compact evidence <docs/neural-policy-results.md>`

Follow {repo}`the neural actor <src/colonist_rl/neural_policy/actor.py::NeuralPolicy>` and {repo}`the observation encoder <src/colonist_rl/neural_policy/observations.py>`. The [manifest example](method.md#from-manifest-to-result) selects this actor in the production runner.
