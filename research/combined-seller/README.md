# Can Compact256 take more original prices and still offer useful counters?

The combined seller keeps V13’s scored buyer and V12’s native 256-visit search. It also keeps Compact256’s bids and original acceptances. After a native refusal or counter, it asks the released V11 seller once using the same invitation and the seller’s own public observation. [V13 buyer](../scored-buyer/README.md) · [V12 architecture](../../website/v12.md)

1. Accept the exact original if V11 accepts it and the seller can legally pay. [Original-acceptance rule](../original-accept-seller/README.md)
2. Use V11’s revised price if it strictly expands the seller’s financeable city, connected settlement or development choices while preserving the choices available by passing or selling at the native price. Public evidence must guarantee the buyer can pay the revision. [Positive seller rule](../positive-seller/README.md)
3. Keep the native reply in the remaining cases, including an incomplete public estimate. The same referee collects the other sellers’ replies, then lets the buyer choose a payable offer or walk away.

## What the historical invitations show

Each alternative starts from its own recorded invitation. The detached market applies the same buyer and remaining sellers, checks the exact transfer and stops at the invitation’s close. These are payment counts across separate forks.

| Historical field | Seller invitations | Recorded native sales | Positive seller | Original acceptance | Combined |
| --- | ---: | ---: | ---: | ---: | ---: |
| V11 buyers, two boards | 125 | 14 | 19 | 27 | 30 |
| V9 buyers, two boards | 136 | 26 | 27 | 41 | 41 |

Against V11, 15 original acceptances and ten positive revisions changed the combined seller’s replies. Three of those revisions closed with a sale after a recorded no-sale. Each made a development card affordable for the seller. The three invitations came from two turns on one board. Both V11 assignments passed the strict worker checks and each had one replica patch. Against V9, the additional publicly funded revision went unpaid because the original-only buyer could choose only an accepted original. One V9 assignment passed the strict checks and also had one replica patch. Neither historical field supplies a strict patch-free cohort. The replays establish willingness, price selection and available purchases at a fixed invitation. Whole-game strength requires the separate fresh-board comparison. [Evidence and typed closures](./evidence.zip) · [Fresh-board protocol](./PROTOCOL.md)

Run `python3 -B research/combined-seller/verify_evidence.py` from the repository root to recalculate the sales and cards exchanged for all four policies from the public invitation records. This requires only the Python standard library. [Invitation records and methods](./evidence.zip) · [Payment verifier](./verify_evidence.py)

## Restore and verify the research selector

Set `V13_RELEASE_ZIP` to the downloaded official `v13.0.0-scored-buyer.zip`. Set `STUDY_INPUTS` to an authorized copy of the eight local inputs listed by the scored-buyer tool and use the documented research Python environment. From the repository root, the verifier restores V13 from the official archive and applies the three public seller layers in sequence. It checks the patch fingerprints, all 258 evaluator files and all seven test files. [Official V13 release](https://github.com/charlestang06/colonist-rl/releases/tag/v13.0.0) · [Local materials and runtime setup](../scored-buyer/README.md#restore-the-full-game-evaluator) · [Combined source patch](./source.zip)

```sh
RESEARCH_PY="$(python -c 'import sys; print(sys.executable)')"
study="$PWD/research/combined-seller"
local_dir=$(mktemp -d)
seller_tree="$local_dir/evaluator"
"$RESEARCH_PY" -B "$study/verify.py" restore "$V13_RELEASE_ZIP" "$seller_tree" \
  --materials "$STUDY_INPUTS"
"$RESEARCH_PY" -B "$study/verify.py" verify "$seller_tree"
PYTHONPATH="$seller_tree/src" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  "$RESEARCH_PY" -B -m pytest -q -c /dev/null -p no:cacheprovider "$seller_tree/tests"
```

The 58 tests exercise the current production runner, typed original and revised payments and cache verification using controlled worker replies. To run the registered manifest, use the authorized native search, bridge, V11 and CPU scoring setup from V13. The exact focal selector is `compact256-native-v11-scored-buyer-combined-positive-original-seller`. [Technical manifest](./technical.json) · [Development manifest](./screen-one.json)
