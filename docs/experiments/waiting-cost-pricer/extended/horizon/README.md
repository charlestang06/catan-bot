# Do the projected points materialize?

On the seven fresh positions where the pricer chose the card, it projected a mean **+0.078 VP** for buying over settling. The actual gain averaged **+0.110 VP** across the three checkpoints. The immediate tradeoff was substantial. Card-first trailed by 0.830 points on the current turn, led by 0.652 on the next own turn and led by 0.509 on the second subsequent own turn. The sampled settlement recommendations also pointed in the right direction on average. Their weighted average forecast was −0.474 points for the card, compared with −0.293 observed. [Per-position checkpoints](checkpoints.jsonl.gz)

The 95% position-bootstrap interval for the observed card advantage on those seven boards was **−0.065 to +0.307 VP**. On the 24 sampled positions where the pricer kept the settlement, it overestimated the settlement's three-checkpoint advantage by **0.181 VP** (95% interval **0.087 to 0.300**). A near-term point can still arrive too late to affect who wins. The card won 47/112 continuations against 43/112 for settling in the first group, and 51/192 against 54/192 in the second. [Forecasts and intervals](summary.json) · [Eventual wins](../positions/README.md)

The first card recommendation in schedule order came at vertex 32 on board 997786082. On turn 63 the player had played two Knights. The quote gave a 44.4% chance of drawing a Knight and favored card-first 1.533 to 1.458. Across 16 matched futures, buying was 0.812 points behind at the current turn end and 1.188 ahead at each of the following two turn ends. The card-first player recovered the site in all 16, but won just one game. Settling first won zero. [Reproducible player observation](vertex-32.json) · [Action histories](../positions/cases.json)

```sh
uv run colonist-rl price-wait --observation docs/experiments/waiting-cost-pricer/extended/horizon/vertex-32.json --site 32
```

The waiting-cost policy estimates extra victory points held at three checkpoints, the end of this turn and the end of each of the next two own turns. We independently measured those points in both purchase branches on the fresh sampled positions. Each checkpoint includes actual purchases, played cards, awards gained or lost, and hidden victory-point cards known to the focal player. If a game ends early, its terminal focal score is carried forward. A separate native score check verifies each recorded value. [Measurement and comparison](study.py) · [Prespecified method](PROTOCOL.md)

Both branches use ordinary v8 after the forced first move. This tests the practical price of buying the card with the continuation the agent actually plays. The projection itself prioritizes the named site and bounds rival actions, trade and later construction. The comparison therefore includes errors from the short forecast as well as differences between the assumed and executed follow-up plans. [Pricer model](../../README.md)

The archived rows can be joined one-to-one to the complete continuations by board and future seed. The verifier checks both shuffled deck digests, every observed dice prefix, the actual first card face, and the winner if a branch terminated by a checkpoint. The samples are clustered by position. The control estimates weight the two fields by their shares of eligible settle decisions. [Full position sample and game outcomes](../positions/README.md)

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
script=docs/experiments/waiting-cost-pricer/extended/horizon/study.py
.venv/bin/python "$script" run --workers 1
.venv/bin/python "$script" score
.venv/bin/python "$script" verify
```
