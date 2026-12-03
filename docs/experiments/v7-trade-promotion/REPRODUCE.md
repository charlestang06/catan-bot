# Reproduce the v7 trade experiments

Start from a checkout of this research revision with the repository's locked Python environment. Full-game cases, observations used to fit recipient choices, weights, and outcome tables are committed under this directory. The native planner and corrected engine revision identifiers are fixed in the [primary protocol](PROTOCOL.md). A checkout with shallow history needs the published v7 source commit and the prior research branch `cytang/trade-pass-value` to regenerate and check every physical layout.

```sh
uv sync --locked --extra dev
study=docs/experiments/v7-trade-promotion
run=runs/v7-trade-promotion
mkdir -p "$run/native" "$run/prior"
git archive a691c401256c738205284ade398be7f0abc2c775 src | tar -xf - -C "$run/native"
git archive 119db9e4845d4930355348bdf8363d50e0f0602b docs/experiments/trade-build-value docs/experiments/trade-pass-value | tar -xf - -C "$run/prior"
export PYTHONPATH="$PWD/$run/native/src"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
.venv/bin/python "$study/games/freeze.py"
.venv/bin/python "$study/adoption/freeze.py"
.venv/bin/python "$study/partner-evaluation/freeze.py"
```

## Primary pricing and deployment

The [native gameplay guide](games/README.md) covers the smoke, development, pilot and 384-board confirmation. Each seat and policy has an individually authenticated checkpoint in the ignored run directory. To analyze the published cases without playing those games again, run the following commands. Each matched assignment keeps its exact layout, seat, opponents and chance. The independent verifier recomputes win differences and bootstrap endpoints from the terminal results.

```sh
for panel in smoke development pilot confirmation; do
  .venv/bin/python "$study/analysis/paired.py" "$panel"
  .venv/bin/python "$study/analysis/verify.py" "$panel"
done
.venv/bin/python "$study/games/official_smoke.py"
.venv/bin/python "$study/primary_verdict.py"
.venv/bin/python "$study/human_replay.py"
.venv/bin/python "$study/human_partner.py"
```

The [analysis guide](analysis/README.md) gives the commands for comparing named destinations and reproducing individual prices and subsequent purchases. The two human replay scripts use native proposer observations at recorded decisions. When the human chose a different action, the replay drops the planner's remembered settlement destination. The recipient calibration check joins a human proposal to its eventual voluntary reply using the game, offer identity, parties and exact price. Inference only sees the proposer observation. These historical offers were selected by humans and leave other people's responses to alternative prices unobserved.

If a policy qualifies on the primary confirmation, all three rivals use it on the separate 96-board deployment panel. Replace `POLICY` with the name in `primary-verdict.json`.

```sh
.venv/bin/python "$study/adoption/run.py" run POLICY --workers 8
.venv/bin/python "$study/adoption/run.py" publish POLICY
.venv/bin/python "$study/adoption/run.py" verify POLICY
.venv/bin/python "$study/adoption/independent.py"
```

## Recipient selection

The [recipient-model guide](partner/README.md) covers the 48 training boards, 16 validation boards, independent reply reconstruction and feature calculations. Each eligible partner receives the same legal price in a separate copy of the native referee and warmed recipient. The primary game always continues with the original learned price and partner. This supplies alternative reply labels on the same hand and board.

The [separate gameplay guide](partner-evaluation/README.md) covers the conditionally triggered 256-board comparison and its independent all-adopters panel. This follow-up has its own physically distinct layout book, hypotheses and promotion rule. Its fit and screen use a different pool of boards from every full-game confirmation. [Partner promotion criteria](partner-evaluation/PROTOCOL.md)

Run `final_verdict.py` after the triggered panels are complete. It checks case hashes, re-applies the registered thresholds to the complete board intervals, and writes the empirical selection into `final-verdict.json`. The public offer alternatives from the simulator and the recorded human replies can also be inspected directly in [the dataset index](../../../datasets/README.md).

## Verify the released package

Use the native source export above to reproduce the experiment. To exercise the deployed default, point Python at the current package source or an extracted release wheel. The commands below replay the final price policy and its protected-pricing rollback from setup through the terminal winner. The frozen cases supply expected exact actions, actual offers and replies, setup, dice and purchases.

```sh
winner=$(jq -r '.selected_price_policy' "$study/final-verdict.json")
package_root="$PWD/src"
export PYTHONPATH="$package_root"
mkdir -p "$run/release-recheck"
for panel in smoke confirmation adoption; do
  .venv/bin/python "$study/release_parity.py" "$winner" "$panel" --source "$package_root" --output "$run/release-recheck/$panel.json"
done
.venv/bin/python "$study/release/adapter.py" --source "$package_root" --check-encoder --output "$run/release-recheck/adapter.json"
```

The adapter check sends archived human and finish-protection requests through a fresh JSettlers Python stdio process. It checks the outgoing price, seat rotation, offer-closed turns, the original protected price and the winning action. The project suite can be repeated with `.venv/bin/python -m pytest -q`. [Primary clean-export check](release/primary-clean-export.json)

To verify a wheel against the checked-out release source, run the following from the repository root. The checker executes the installed code from a temporary directory, compares every packaged Python source file with this checkout, and exercises normal and trade-disabled CLI games.

```sh
uv build --offline --wheel --out-dir "$run/wheel"
.venv/bin/python "$study/release/wheel.py" "$run/wheel/colonist_rl-0.1.0-py3-none-any.whl" learned --output "$run/release-recheck/wheel.json"
```

The two source-only audits recorded their exact commands, output hashes and tested revisions. [Primary clean export](release/primary-clean-export.json) · [Recipient and adoption clean export](release/final-clean-export.json)
