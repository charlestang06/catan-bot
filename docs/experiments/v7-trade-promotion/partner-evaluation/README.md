# Conditional recipient-selection gameplay test

The recipient model won **383 of 1,024** matched confirmation games, against **373 for the learned price** and **309 for protected v7**. Its gain over the learned policy was **+0.98 percentage points**. It missed the registered two-point threshold and its simultaneous interval crossed zero. The learned policy retained the primary selection. The rule stopped the recipient experiment before its conditional all-adopters panel. [Full results](confirmation/summary.json) · [Registered promotion rule](PROTOCOL.md)

| Difference across 256 fresh boards | Percentage points | Paired 95% interval | Simultaneous 95% interval | Left-only / right-only wins |
| --- | ---: | ---: | ---: | ---: |
| Recipient model − protected v7 | +7.23 | +3.81 to +10.55 | +3.32 to +11.04 | 179 / 105 |
| Recipient model − learned price | +0.98 | −1.46 to +3.42 | −1.76 to +3.81 | 86 / 76 |

The recipient model gained +7.42 points over protected v7 against three protected rivals and +7.03 against the specialist lineup. Its gains over the learned reference were +1.17 and +0.78 points in those lineups. The pre-confirmation pilot recorded 16 recipient-model, 13 learned and eight protected wins in 32 games per policy. It was excluded from the comparisons above. [Pilot](pilot/summary.json) · [Confirmation by pool and seat](confirmation/summary.json)

**Descriptive replication of learned pricing.** On these 256 additional boards the learned policy beat protected v7 by **6.25 percentage points** (373 versus 309 wins in 1,024 matched assignments, ordinary 95% whole-board interval **+3.22 to +9.28**). Only learned won on 163 assignments and only protected v7 won on 99. This independent comparison sits outside the registered recipient promotion tests. To reproduce it, load the confirmation archive and call `analysis.paired(rows, "learned", "default")` using its `ci95` interval. [Replicated contrast and input hashes](confirmation/secondary-results.json) · [Matched cases](confirmation/cases.jsonl.gz)

**Finding an acceptor changed play more often than it changed the winner.** Across 633 games with a first recipient change at an otherwise identical game state and price, only the model's recipient accepted in 480, only the original recipient accepted in 15, both accepted in 69 and both refused in 69. Following those first offers, 447 model paths and 64 learned paths had an accepted deal followed by a paid purchase that turn. The other 391 assignments had identical terminal histories. With all later trade decisions included, the model redirected 979 offers and 828 were accepted. Median global turn of the first paid purchase was eight with the recipient model and nine with the learned reference. Actual proposal latency on separately evolving game paths was 1.10 / 17.14 ms median / p95 for the model and 0.86 / 11.70 ms for the learned reference. [Complete paired records](confirmation/cases.jsonl.gz) · [Offer and timing distributions](confirmation/summary.json)

On board 199207000 at global turn seven, seat two offered one brick for one wood. The original recipient, seat three, declined as the model's 1.67% estimated acceptance suggested. The model chose seat one at 99.32%, and seat one accepted. Seat two then paid for road edge 51 and went on to win. On the original learned path seat one won. This case was the earliest accepted first reroute in board/seat order. Both complete replays matched their archived terminal action hashes. [Changed decision, public features and both native replies](confirmation/first-reroute.json)

## Design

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
