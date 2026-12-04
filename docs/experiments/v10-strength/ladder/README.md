# Sequential price ladder release candidate

The `v10-ladder` selector (called `v10` at qualification commit `a5c0544`) uses pinned V9 for moves and incoming offers. Its outgoing policy estimates which sellers can pay a one-for-two price, how a trade changes each player’s purchase options and how easily the buyer could produce or export the cards. It skips repeated premium terms for a seller in the same material position. A known finish takes priority. On the last submission, an available V9 direct quote takes priority. When V9 has no offer, the ladder can still use the final invitation. The full identity is `v9-neural-economic-value+robber-forecast+discard-value+multi-offer-premium-ladder`. [Release source](../../../../src/colonist_rl/v10_market.py)

The release and research implementations produced exactly the same prices, ordered audiences and passes on all 370 replayed decisions. V9 also matched across builds. Each digest covers every ordered decision in its field. [Research receipt](research.json) · [Release receipt](release.json)

| Archived opportunities | Decisions | Ladder offers | V9 offers | Different choices | Ladder / V9 p95 CPU ms | Ladder / V9 p95 elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Two production V9 prefixes | 195 | 142 | 100 | 72 | 2.854 / 1.698 | 22.172 / 14.220 |
| Five human STAC development games | 175 | 161 | 118 | 107 | 5.688 / 3.170 | 37.587 / 26.292 |

The production prefixes cover every post-roll PLAY_TURN quote decision through turn 40 on boards 1900723501 and 1683724395 with four V9 seats. They retain the original invitation budgets, seller refusals and settlements. Of 50 opportunities with refusals, the ladder changed 19. Of 56 opportunities following a settlement, it changed 10. It retained all 20 direct quotes V9 made on its final invitation. The 175 human menus sample up to 35 choices per game from the repository’s STAC development partition, with a fresh three-submission budget at each menu. This checks pricing across a different distribution of hands and boards. [Production player observations and histories](production-prefix.jsonl.gz) · [STAC development data](../../../../datasets/stac-decisions-v1/README.md)

Timing covers individual quote calls in one Python 3.13.2 process on arm64 macOS. The two policies alternate which one prices each menu first. Elapsed time includes contention from concurrent jobs. The qualification protocol measures the median of per-game p95s on complete games. Seller responses here come from the archived V9 histories. Independent full games are needed to measure how people or bots would respond to the alternative prices and whether changing the offers improves the win rate. [Qualification protocol](../PROTOCOL.md)

## Release preflight

The shared production runner replayed all four focal seats on the first two fifth-screen boards in each of the three benchmark fields. Every non-latency outcome field matched the archived research source, including winners, scores, steps, market decisions and activity counters. All 24 ladder and 24 pinned-V9 games resolved. Ladder won 13/24 and V9 won 9/24 on these reused development assignments. This replay verifies behavior on the original boards. It contributes no new boards to the strength comparison. Median per-game p95 decision and quote time was 65.48 and 32.68 ms for ladder, compared with 64.57 and 23.41 ms for V9. [Per-field results](../artifacts/ladder-implementation-check/REPORT.md) · [Exact comparison digests](implementation-check.json) · [Checksummed manifests and game records](../artifacts/ladder-implementation-check/receipts.tar.gz)

The official JSettlers2 2.6.10 server completed a four-robot game in 46 turns. Each seat reported the expected ladder identity and no worker fell back. Seat 3 reached 10 points, with final seat-order scores of 5, 5, 3 and 10. Of 109 offers, 53 addressed multiple sellers and 36 trades settled. The peak was three offers in one turn. [Native receipt](native/receipt.json) · [Public referee journal](native/public-replay.jsonl.gz) · [Server and worker log](native/server.log.gz)

Two independent offline wheel builds from a clean archive of `74e1751` produced the same 569,202-byte wheel. Its SHA-256 is `d88f6f5d349540f1f108dfe9414b799659a7a0bf5c361da4ce226c0f28b72a86`. The isolated install loaded all six model assets recorded on the V9 reference tag. Its unqualified CLI selected the price ladder, and explicit `v9-discard-value` and `v10-pilot` selected their original policies. Each CLI check stopped after one setup step. [Ladder wheel and checkpoint receipt](release-wheel.json)

The earlier adaptive-market candidate at `51e690b` has separate matched-game and native receipts. Its published wheel SHA-256 is `6fe07c0e123721aa0c648d04b69d89ee38e33a6b819a6b3b5b2ecf04ac9508e4`, and its model identity ends in `v10-adaptive-market`. The ladder preflight uses the source checkout at `74e1751` and its model identity ends in `multi-offer-premium-ladder`. [Earlier matched-game checks](../implementation-check.json) · [Earlier native receipt](../native/receipt.json) · [Earlier wheel receipt](../release-wheel.json)

## Reproduce the audit

Start in the release checkout. The script reads frozen public views and archived histories. The reference command needs the `90c31ce` research commit present in Git.

```sh
audit=docs/experiments/v10-strength/ladder
work=$(mktemp -d)
git archive 90c31cee0f94f0b3550fa16fd5443238ac3f938f src/colonist_rl | tar -x -C "$work"
export PYTHONHASHSEED=917406 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
PYTHONPATH="$work/src" .venv/bin/python "$audit/check.py" --selector v10-ladder-market --compare "$audit/research.json" --output "$work/research.json"
PYTHONPATH=src .venv/bin/python "$audit/check.py" --compare "$work/research.json" --output "$work/release.json"
```

| Input | SHA-256 |
| --- | --- |
| Production trace in this directory | `33af66e535da269a4a4e6a81c28846e917e67e87c6218020c623b6c8c18f6141` |
| STAC development decisions | `25861e569fd81581e654dd4430996ee4a0419c2fc2363bd9c7febee320ba68f1` |
| Research ladder module at `90c31ce` | `0c36495de1a73ae7bd69ed38f7ccaa554ae60954b14bc5f302068d09bd347cd6` |
| Release ladder module | `31db042e60f6ac94bb6594dd125ad83210b0de2435a0c847144cb95e8959e95e` |


## Reproduce the full-game comparison

From the release checkout, extract the previously archived fifth-screen panel and the ladder smoke into separate directories. Their original checksummed cache blocks may share the same local cache directory.

```sh
study=docs/experiments/v10-strength
work=$(mktemp -d)
mkdir -p "$work/original" "$work/release"
git show "2627e19ed452b372da34d492883bbcee5c13dcd5:$study/artifacts/screen5/receipts.tar.gz" | tar -xz -C "$work/original"
tar -xzf "$study/artifacts/ladder-implementation-check/receipts.tar.gz" -C "$work/release"
cp "$work"/release/cache/*.json "$work/original/cache/"
PYTHONPATH=src .venv/bin/python "$study/verify_implementation.py" "$work/original/records" "$work/release/records" "$work/original/cache" --arm ladder > "$work/check.json"
cmp "$study/ladder/implementation-check.json" "$work/check.json"
```

The three frozen smoke specifications use a 4,000-step cap and a single worker per field. Each field can be rerun with `python -m colonist_rl.v9_research` and the hash seed and thread settings given above. [Strong field](../inputs/ladder-implementation-check/strong.json) · [Mixed field](../inputs/ladder-implementation-check/mixed.json) · [Human-style field](../inputs/ladder-implementation-check/human-style.json)
