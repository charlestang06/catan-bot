# Opponent-specific ladder development study

The primary comparison measures personalized pricing against the plain premium ladder on 60 matched assignments. Pinned V9 provides a third win-rate and latency reference. Fifteen distinct boards span three opponent fields. The production evaluator plays each board from all four focal seats with at most three outgoing submissions per turn.

Every seat begins with the same four neutral prior observations. An addressed refusal updates the named recipient's estimate. A completed exchange updates the settling seat. The planner tracks responses to premium terms and to all offers separately, combining them with 75% and 25% weight. It keeps estimates through later turns in the same game. Public hand samples limit the adjusted probability of a deal to the fraction that could pay. Estimates influence premium price choice and audience inclusion. When two recipients have very similar economic value, an established trading partner can receive priority. Plain and personalized players retain the same purchase valuations, direct final-slot fallback and winning-turn protection. [Frozen protocol and runtime](protocol.json)

With neutral priors, the new planner and the original ladder from commit `a6ff84c3779e26c57b3dfa1597f0f8b22fb7a3c1` produced identical ordered audiences and terms on 195 stored production development quote menus. Of those, 142 proposed a trade. During this study, each personalized decision records the plain selection using the same purchase calculations, position and public turn history.

The personalized ladder won 27 of 60 games, compared with 28 for the plain ladder and 23 for pinned V9. Its personalized-minus-plain win-rate difference was −1.67 percentage points, with a 95% board-bootstrap interval from −10.00 to +6.67. It changed 504 of 2,370 reached offer opportunities (21.3%), settled 610 outgoing trades from 2,174 invitations, and paid 0.866 cards per card acquired. The plain ladder settled 592 trades from 2,312 invitations and paid 0.864. [Paired field results and bargaining outcomes](REPORT.md)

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


To verify the archived games without playing again, use the same environment and extract the original packets into an empty directory. The output reproduces the report, numeric summary and compressed archive.

```sh
mkdir -p runs/verify-opponent-ladder
tar -xzf docs/experiments/v10-opponent-ladder/receipts.tar.gz -C runs/verify-opponent-ladder
.venv/bin/python docs/experiments/v10-opponent-ladder/report.py \
  runs/verify-opponent-ladder/records runs/verify-opponent-ladder/cache \
  --output runs/verify-opponent-ladder/recomputed
```
