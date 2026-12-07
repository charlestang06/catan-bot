# A seller challenger for the Compact256 scored buyer

The experimental selector `compact256-native-v11-scored-buyer-positive-seller` keeps released simulator V13’s offers and final-price scoring and V12’s native 256-visit physical search. It adds a review only when another player is buying. The buyer can choose a price or walk away once all sellers reply. An off-turn seller can change its own reply, but the buyer may still pay a different seller or walk away. The seller's reply and the referee's payment are separate events. [V13's scored buyer](../scored-buyer/README.md) · [V12 native player](../../website/v12.md)

## When the seller changes a reply

The seller asks Compact256 for its usual reply once and preserves a native acceptance at the original price. After a native decline or counter, the released V11 posterior seller reviews the same invitation. The challenger uses V11’s reply only when it meets both requirements.

1. Every assignment of hidden resource cards consistent with the public bounds can fund the buyer’s side. The proof uses public hand sizes, known card bounds, the finite bank, and the cards the buyer already offered. It uses the seller’s own cards to account for the remaining stock. Possible funding alone keeps the native reply.
2. The V11 price preserves every purchase family available after declining or receiving the native price at its stated terms, and adds at least one. The rule checks a city on an existing settlement, a connected settlement, and a development card still in the deck. It counts bank and port exchanges using the current public bank and checks each family separately.

The cutoff is a strict expansion of purchase options. If the seller already has the same options or the public information cannot establish the proof, it keeps the native reply. For an off-turn seller, an affordable purchase is an option for later play. Other players still have moves before the seller can use it. [Exact policy and fixtures](./source.zip)

## What the historical replay establishes

The audit recovered the original native answer on all 125 seller invitations from two previously selected boards with V11 opponents. The production adapter kept 113 and switched 12 across eight turns. Each alternative replay starts from its recorded invitation and ends when the referee closes it. Five previously unpaid invitations would have paid the focal seller across four turns. Two would have paid the original price and three a counteroffer. Four payments would have made a development card newly affordable and one would have made a settlement newly affordable. Five other switched invitations still went unpaid, and two still paid another seller.

On turn 48 of board 902612728, the buyer offered one grain for two wool. Native countered with three wool for two lumber and one grain. The buyer walked away. In the replay, the challenger accepted the original price. That payment would have funded a development card for the seller. The buyer could buy its own development card directly before the trade and after one maritime exchange afterward.

Across all 12 changed replies, the buyer gained or lost zero purchase families after reachable maritime exchanges. The production engine searched 291 positions across the native branches and 308 across the V11 branches. Neither price gave the buyer a one-build win by city or settlement. Both recorded trajectories met the strict worker-health criteria and each had one replica patch. These replays end at payment or withdrawal. Later purchases, playing strength and latency belong to the full-game study. [Public price records, purchase options and verifier](./seller-diagnostics.zip)

Run these checks from the directory containing this guide and the archives.

```sh
seller_dir="$PWD"
audit_dir=$(mktemp -d)
unzip -q "$seller_dir/seller-diagnostics.zip" -d "$audit_dir"
(
  cd "$audit_dir" &&
  shasum -a 256 -c SHA256SUMS &&
  python -B verify.py
)
unzip -p "$seller_dir/seller-diagnostics.zip" actor-replay.json | python -m json.tool
```

The verifier checks the published typed prices, payment destinations, purchase families and one-build outcomes. The archive includes first-party audits and filtered public facts. It omits raw referee tapes, hidden hands, model weights and binaries.

## Restore and test the selector

Use a repository clone with `research/scored-buyer` and the pinned Python environment. Run the following from the repository root. Set `STUDY_INPUTS` to your authorized copy of the local materials listed by the scored-buyer tool. The restore assembles the exact released V13 evaluator in a separate directory. [Scored-buyer restore instructions and runtime requirements](../scored-buyer/README.md#restore-the-full-game-evaluator)

```sh
export SELLER_DIR="$PWD/research/positive-seller"
export STUDY_INPUTS=/absolute/path/to/authorized/study-source
RESEARCH_PY="$(python -c 'import sys; print(sys.executable)')"
scratch=$(mktemp -d)
seller_tree="$scratch/evaluator"
mkdir "$scratch/source"

git fetch origin tag v12.0.0
"$RESEARCH_PY" -B research/scored-buyer/scored_buyer.py materials
"$RESEARCH_PY" -B research/scored-buyer/scored_buyer.py restore "$seller_tree" \
  --materials "$STUDY_INPUTS"
unzip -q "$SELLER_DIR/source.zip" -d "$scratch/source"
(
  cd "$scratch/source" &&
  shasum -a 256 -c SHA256SUMS
)
git -C "$seller_tree" apply --check "$scratch/source/native-positive-seller.patch"
git -C "$seller_tree" apply "$scratch/source/native-positive-seller.patch"
(
  cd "$seller_tree" &&
  PYTHONPATH="$seller_tree/src" "$RESEARCH_PY" -B -m pytest -q -c /dev/null \
    -p no:cacheprovider tests/test_native_positive_seller.py \
    tests/test_public_seller_opportunity.py tests/test_native_singleton_buyer*.py
)
```

These five modules contain 38 first-party tests. They cover the funding proof, typed seller replies and referee payments, and the inherited buyer. The tests use controlled worker replies and need no running native or scoring service.

With the native package, OSP bridge, checkpoints, CPU service, fixed Python hash seed and thread settings from the V13 setup, verify the patched installation. The command checks 258 evaluator files, validates both manifests, and fingerprints the installed native, CPU-value and V11 assets. The output reports `matches_reference_host_and_runtime`. A different runtime identifies a new measurement. [Installation verifier](./verify_installation.py) · [V13 environment](../../website/v13.md#replay-or-run-v13)

```sh
"$RESEARCH_PY" -B "$SELLER_DIR/verify_installation.py" "$seller_tree"
```

## Registered full-game screens

The focal policies are native V12, released V11, simulator V13 and the seller challenger. The [four-board technical manifest](./technical.json) rotates each policy through every seat for 64 games. The [12-board development manifest](./screen-one.json) uses 192 games. Both use the same mixed field of one native V12 and two V11 opponents, a 4,000-step cap, and the simulator's clockwise counteroffer market with public bank counts and completed discard baskets.

The technical screen requires changed seller replies on at least two boards, an actual payment that funds a new purchase family, and continued buyer review on at least two boards. Both seller callback and bidding-through-next-move p95 must be at most 20% slower than native. A passing technical screen opens the 12-board development stage. Across its 48 seats per policy, a fresh repeat requires at least two more wins than each of V12 and V11, at least one more than V13, mean place at least as good as all three, and gains against native on more than one board. Both stages use one worker and the same cache. The production runner needs the authorized native and scoring installations. [V13 simulator setup](../../website/v13.md#replay-or-run-v13) · [Shared runner and cache](../../docs/v9-research.md)

The technical stage requires all 64 games to finish without scoring errors, worker fallbacks or replica repairs. The development report counts unresolved games and compares both all resolved pairs and the pairs that pass the worker-health checks. Its 95% intervals use 30,000 resamples of whole boards, keeping the four seats paired on every draw.

```sh
PYTHONPATH="$seller_tree/src" "$RESEARCH_PY" -B -m colonist_rl.v9_research \
  --manifest "$SELLER_DIR/technical.json" --output "$seller_tree/results/technical" \
  --cache "$seller_tree/results/cache" --workers 1
```
