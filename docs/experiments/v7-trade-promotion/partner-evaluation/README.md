# Conditional recipient-selection gameplay test

The [preregistered development screen](PROTOCOL.md) is required before any held-out gameplay. The driver checks both independent inputs: the learner's accepted-recipient gain on 16 separate development boards and its Brier score against a training-only constant. It authenticates the fit cases, validation cases, coefficients, independent verification, frozen board book and policy sources. Its atomic checkpoints live under the ignored `runs/v7-trade-promotion/partner-evaluation` directory.

The full-game study uses the same native v7 simulation loop and ordinary policy as the primary. For every focal D decision, an independent application of the installed learned proposer must pass or send on the same public state, preserve its protected offer, and match the exact give and receive baskets. A redirected receiver must pass the guard and exact offer validation. D's rival is a normal live policy and can decline. During the deployment test, separate D instances occupy all three opposing seats, and the focal slot either uses D or protected v7.

The primary result binds the reference R. If C qualifies for the primary, R is C. Otherwise R is the installed human-trained learned policy L. The default and D can precompute blind paired games after passing the development screen. Each arm must complete its own two-board technical smoke before the eight-board pilot and its pilot before confirmation. Use all 256 confirmation boards and all four seats for the decision. The registered difference thresholds and simultaneous intervals are implemented in [analysis.py](analysis.py). If D qualifies, its separate 96-board all-D-opponents check uses a two-sided 95% whole-board interval and requires its lower endpoint to exceed −4.0 points.

## Reproduce a triggered test

Start from the same pinned source export as the [primary game harness](../games/README.md). The final primary verdict must exist to run the reference arm or publish a complete panel. Substitute the reference named by that verdict for `ref`. Execute this block only if the [16-board model screen](../partner/README.md) passed.

```sh
p=docs/experiments/v7-trade-promotion/partner-evaluation
export PYTHONPATH="$PWD/runs/v7-trade-promotion/native/src"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
ref=$(jq -r '.provisional_policy | if . == "candidate" then "candidate" else "learned" end' docs/experiments/v7-trade-promotion/primary-verdict.json)
for panel in smoke pilot confirmation; do
  .venv/bin/python "$p/run.py" run "$panel" --arms default "$ref" partner --workers 6
  .venv/bin/python "$p/run.py" publish "$panel"
  .venv/bin/python "$p/analysis.py" "$panel"
done
.venv/bin/python "$p/inspect_recipient.py" confirmation
```

When the 256-board result qualifies, run the following final check.

```sh
.venv/bin/python "$p/run.py" run adoption --arms default partner --workers 6
.venv/bin/python "$p/run.py" publish adoption
.venv/bin/python "$p/analysis.py" adoption
```

Every reported win comes from a complete terminal four-player game. All cases retain matched openings, common dice, actual replies, turn-by-turn paid builds, per-call proposal latencies and the focal player's remembered destination. The independent [recipient inspection](inspect_recipient.py) selects the earliest board/seat whose first actual reroute was accepted, or the earliest reroute if every first reroute was declined. It reconstructs the seven public features and per-partner probabilities and repeats the learned policy on the same starting game through that decision to observe what its originally named recipient actually did. The full-game comparison remains D versus the registered R.
