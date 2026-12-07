# When should Compact256 accept the original price?

The experimental selector `compact256-native-v11-scored-buyer-original-accept-seller` keeps V13’s buyer and V12’s native 256-visit search. It changes one decision. When another player offers a trade, Compact256 can accept the posted price, counter, or decline. If Compact256 would counter or decline, this seller asks the released V11 pricing policy whether it would accept the original. The buyer still chooses whom to pay after all sellers reply. [V12 architecture](../../website/v12.md) · [Released V13 buyer](../../website/v13.md)

## Why try original acceptances?

On the 28 completed mixed-field development boards, each policy played the same 112 board seats against one native V12 and two V11 opponents. V11 accepted 20.2% of the original prices its hand could pay. Native V12 accepted 12.7%. V11 also received payment on 44.3% of its counteroffers, compared with 26.5% for V12.

| Focal seller | Invitations | Accepted original | Countered | Paid at original price | Paid a counteroffer |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native V12 | 5,211 | 531 | 1,198 | 451 | 317 |
| Released V11 | 5,565 | 932 | 1,080 | 761 | 478 |
| Released V13 | 5,220 | 518 | 1,160 | 437 | 310 |

V11 completed 4.21 more sales per seat than V12. The 95% interval was 3.54 to 4.86, resampling entire boards within each panel. Greater willingness to accept originals accounted for 2.63 of those sales per seat in a decomposition of the observed rates. The players received different invitations as their games unfolded. A second check examined 95 V13 buyer menus containing a payable revision from both a native seller and at least one V11 seller. On those same menus, the buyer paid 38 native revisions, 38 V11 revisions and 12 V11 originals. It withdrew seven times. [Matched outcomes](../../docs/experiments/v12-release/PRICING.md#which-games-did-v11-win-that-both-compact256-players-lost) · [Seller census and common menus](./evidence.zip)

## How the seller chooses

1. Ask the native worker for its reply. Return a native original acceptance immediately.
2. For a native counter or refusal, give V11 the seller’s own observation and its public estimate of other hands. If that estimate is unavailable, submit the native reply.
3. If V11 accepts and the posted offer is legal and affordable for the seller, submit an acceptance at the exact original terms. Otherwise submit the original native reply.

The referee records the submitted response, the buyer’s final choice, and the transfer. A rival can receive the payment even when the focal seller accepts. Native continues to generate the seller’s counteroffers. This variant has no seller price multiplier or additional value-model call. The earlier positive seller can also substitute V11 counters, and requires a newly affordable city, settlement or development card before changing its reply. [Source patch and focused tests](./source.zip) · [Positive seller rule](../positive-seller/README.md)

## What happened when the originals were accepted?

Each replay starts from one recorded invitation. The remaining sellers respond, the original buyer chooses a deal or withdraws, and the production referee settles the price. Later invitations on the same turn start from their original recorded states.

| Historical buyer field | Seller invitations | Replies changed | Additional sales to Compact256 | Distinct turns with an additional sale |
| --- | ---: | ---: | ---: | ---: |
| V11, two boards | 125 | 15 | 13 | 11 |
| V9, two different boards | 136 | 16 | 15 | 11 |

Against V11 buyers, nine changes replaced a counter and six replaced a refusal. Twelve unpaid offers became sales and one payment moved from another seller to Compact256. One existing sale moved from the counter price to the original price. The last change still paid the same rival. Across the matched forks, Compact256 gained the ability to fund a connected settlement once and a development card once. Two alternatives on one turn gave the buyer access to a development card and one other alternative took that option away. All 30 branches had complete legal-action searches. Neither branch on any invitation let the buyer win immediately by building a city or settlement. Both recorded assignments met the strict worker checks and each required one replica patch.

Against V9 buyers, 13 previously unpaid offers became sales and two existing payments moved to Compact256 at identical terms for the buyer. Extra sales could also help the opponent. Six changed invitations gave the buyer access to a city or connected settlement after maritime exchange. Those six invitations came from three turns in one assignment outside the strict worker cohort. The two additional sales on the strict assignment preserved the buyer’s purchase options. These forks end when the market closes. They measure which prices settle and what becomes affordable. [Typed payments, purchase access and methods](./evidence.zip)

## Run the fresh-board comparison

Fresh-board strength results for both seller variants are pending. The five focal policies are native V12, released V11, released simulator V13, the positive seller and the original-acceptance seller. Every focal policy plays all four seats against one native V12 and two V11 opponents. The four-board technical stage has 80 games. It requires paid changes on at least two boards, reliable worker and payment records, and a 20% limit on additional p95 latency for buyer turn decisions and seller replies. A pass opens a separate 12-board development screen with 240 games.

In the development screen, the original-acceptance seller must win at least two more of its 48 seats than each of V12 and V11, and at least one more than each of V13 and the positive seller. It must also match or improve mean finishing place against all four. The comparison reports unresolved games, paired gains and losses, whole-board uncertainty, worker health and latency. An independent repeat on fresh boards would be the next strength test after a passing screen. [Full-game protocol](./PROTOCOL.md) · [Technical manifest](./technical.json) · [Development manifest](./screen-one.json) · [Production runner](../../docs/v9-research.md)

The evidence verifier uses the Python standard library. From the repository root, run it to check the bundled prices and summaries.

```sh
python3 -B research/original-accept-seller/verify.py
```

For live games, follow the parent restoration steps in order. Restore the released scored-buyer evaluator, apply the public positive-seller patch in that separate directory, and verify the result. Keep the documented native, model and Python environment settings. Set `seller_tree` to the restored directory and `RESEARCH_PY` to that environment’s Python executable. Then apply the original-acceptance source layer. The verifier checks all 258 evaluator files, the new fixtures and the installed assets used by both manifests. Its output identifies whether the host and runtime match the registered study. [Restore the parent evaluator](../positive-seller/README.md#restore-and-test-the-selector)

```sh
study="$PWD/research/original-accept-seller"
scratch=$(mktemp -d)
unzip -q "$study/source.zip" -d "$scratch"
git -C "$seller_tree" apply --check "$scratch/source.patch"
git -C "$seller_tree" apply "$scratch/source.patch"
"$RESEARCH_PY" -B "$study/verify.py" --tree "$seller_tree"
(
  cd "$seller_tree" &&
  PYTHONPATH=src "$RESEARCH_PY" -B -m pytest -q -p no:cacheprovider \
    tests/test_original_accept_seller.py tests/test_native_positive_seller.py \
    tests/test_public_seller_opportunity.py tests/test_native_singleton_buyer*.py
)
PYTHONPATH="$seller_tree/src" "$RESEARCH_PY" -B -m colonist_rl.v9_research \
  --manifest "$study/technical.json" --output "$seller_tree/results/original-accept/technical" \
  --cache "$seller_tree/results/cache" --workers 1
```
