# Opponent-specific ladder development study

The primary comparison measures personalized pricing against the plain premium ladder on 60 matched assignments. Pinned V9 provides a third win-rate and latency reference. Fifteen distinct boards span three opponent fields. The production evaluator plays each board from all four focal seats with at most three outgoing submissions per turn.

Every seat begins with the same four neutral prior observations. An addressed refusal updates the named recipient's estimate. A completed exchange updates the settling seat. The planner tracks responses to premium terms and to all offers separately, combining them with 75% and 25% weight. It keeps estimates through later turns in the same game. Public hand samples limit the adjusted probability of a deal to the fraction that could pay. Estimates influence premium price choice and audience inclusion. When two recipients have very similar economic value, an established trading partner can receive priority. Plain and personalized players retain the same purchase valuations, direct final-slot fallback and winning-turn protection. [Frozen protocol and runtime](protocol.json)

With neutral priors, the new planner and the original ladder from commit `a6ff84c3779e26c57b3dfa1597f0f8b22fb7a3c1` produced identical ordered audiences and terms on 195 stored production development quote menus. Of those, 142 proposed a trade. During this study, each personalized decision records the plain selection using the same purchase calculations, position and public turn history.

## Reproduce

Use the pinned Python environment in a checkout containing this study. Run from the project root. Review the original manifest JSONs in `docs/experiments/v10-strength/inputs/opponent-ladder`. The analyzer verifies their digests, regenerated board IDs, player identities, source and all checksummed four-game blocks.

```sh
export PYTHONPATH=src PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
stage=opponent-ladder
for field in strong mixed human-style
do
  .venv/bin/python -m colonist_rl.v9_research \
    --manifest "docs/experiments/v10-strength/inputs/$stage/$field.json" \
    --output "runs/$stage/records/$field" --cache runs/v9-research-cache --workers 1
done
.venv/bin/python docs/experiments/v10-opponent-ladder/report.py \
  "runs/$stage/records" runs/v9-research-cache --output "runs/$stage/report"
```
