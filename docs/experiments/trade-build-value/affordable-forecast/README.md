# Conditioning the forecast on immediately affordable builds

The full scorer considers the cost of a purchase when evaluating its payoff. The exploratory challenger also conditions the probabilities on what the actor could buy with the proposed transfer. It retains the probabilities for currently affordable build kinds, includes the no-build outcome, and divides by their sum. It applies the same payoff vector, learned price logit, eligible terms, partner model and same-turn win guard as the full scorer. Other players see its actual offer and choose their legal responses. [Method and fixed sample](protocol.json) · [Implementation](ranker.py)

The follow-up was specified after the human transfer audit, which found 36 immediately unavailable top predictions among the 56 held-out exchanges. That historical comparison motivated the change. Gameplay evaluates the hypothesis on 64 prospectively designated simulator boards with all four focal seats and the same harder opponent pool. These boards are the first 64 of the main confirmation set. Count each assignment once when combining study coverage. [Human audit](../human-transfer/README.md)

The comparison verifies every archived board and seat against the sealed layout, clockwise lineup and chance seed. It also verifies the follow-up source, the underlying gameplay sources and v5 policy archive. For the first changed proposal in a game, it checks both submitted prices, the probabilities retained for each price and the resulting scores on their common public history. The offer logger's `predictions.history` field contains the original championship forecast. The conditioned probabilities for both prices are in `deviations_vs_original`. The comparison writes its archive hashes and matched sample to a separate verification receipt. [Smoke receipt](smoke-verification.json)

## Results

| Comparison on 256 matched assignments | Conditioned / reference wins | Difference in win rate | 95% whole-board interval |
| --- | ---: | ---: | ---: |
| Conditioned vs. original history forecast | 103 / 104 | −0.39 pp | −3.91 to +3.13 |
| Conditioned vs. learned price scorer | 103 / 102 | +0.39 pp | −3.91 to +4.30 |
| Conditioned vs. protected v5 | 103 / 81 | +8.59 pp | +1.95 to +15.23 |

In 109 of the 256 assignments, the affordability rule changed at least one price or recipient. The recipients accepted 65 of these first changed offers versus 50 for the original forecast. The conditioned policy won ten games the original lost, while the original won eleven the conditioned policy lost. The other 147 assignments had identical offers, action traces and winners. The conditioned scorer sent 2,112 offers, of which 1,191 were accepted. The median and 95th percentile proposal times over 4,381 calls were 1.25 and 19.81 ms. [Paired analysis and other controls](confirmation-comparison.json) · [Verification receipt](confirmation-verification.json)

The first disagreement occurred on turn 10 of board 198966000. Seat one wanted a wheat. The original forecast offered a sheep to seat four, who declined. The conditioned scorer offered an ore to seat two. Seat two accepted and seat one bought a development card. The archived record includes the forecast probabilities before and after conditioning, build values and both offers at the same pre-action state. [Decision details](confirmation-comparison.json) · [All 256 assignments](confirmation.jsonl.gz)

## Reproduction

From the repository root with the [frozen environment](../REPRODUCE.md) active, use the following commands. The comparison reads the original arms' published case files for those same assignments. The challenger can rebuild missing v5 reference checkpoints locally.

```sh
arm=docs/experiments/trade-build-value/affordable-forecast
.venv/bin/python -m pytest -q "$arm/test_compare.py"
.venv/bin/python "$arm/run.py" lock
.venv/bin/python "$arm/run.py" smoke --workers 1
.venv/bin/python "$arm/compare.py" smoke
.venv/bin/python "$arm/run.py" confirmation --workers 4
.venv/bin/python "$arm/compare.py" confirmation
```
