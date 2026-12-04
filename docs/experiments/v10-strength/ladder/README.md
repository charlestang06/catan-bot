# Sequential price ladder release candidate

The `v10` selector on this branch uses pinned V9 for moves and incoming offers. Its outgoing policy estimates which sellers can pay a one-for-two price, how a trade changes each player’s purchase options and how easily the buyer could produce or export the cards. It skips repeated premium terms for a seller in the same material position. A known finish takes priority. On the last submission, an available V9 direct quote takes priority. When V9 has no offer, the ladder can still use the final invitation. The full identity is `v9-neural-economic-value+robber-forecast+discard-value+multi-offer-premium-ladder`. [Release source](../../../../src/colonist_rl/v10_market.py)

The release and research implementations produced exactly the same prices, ordered audiences and passes on all 370 replayed decisions. V9 also matched across builds. Each digest covers every ordered decision in its field. [Research receipt](research.json) · [Release receipt](release.json)

| Archived opportunities | Decisions | Ladder offers | V9 offers | Different choices | Ladder / V9 p95 CPU ms | Ladder / V9 p95 elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Two production V9 prefixes | 195 | 142 | 100 | 72 | 2.854 / 1.698 | 22.172 / 14.220 |
| Five human STAC development games | 175 | 161 | 118 | 107 | 5.688 / 3.170 | 37.587 / 26.292 |

The production prefixes cover every post-roll PLAY_TURN quote decision through turn 40 on boards 1900723501 and 1683724395 with four V9 seats. They retain the original invitation budgets, seller refusals and settlements. Of 50 opportunities with refusals, the ladder changed 19. Of 56 opportunities following a settlement, it changed 10. It retained all 20 direct quotes V9 made on its final invitation. The 175 human menus sample up to 35 choices per game from the repository’s STAC development partition, with a fresh three-submission budget at each menu. This checks pricing across a different distribution of hands and boards. [Production player observations and histories](production-prefix.jsonl.gz) · [STAC development data](../../../../datasets/stac-decisions-v1/README.md)

Timing covers individual quote calls in one Python 3.13.2 process on arm64 macOS. The two policies alternate which one prices each menu first. Elapsed time includes contention from concurrent jobs. The qualification protocol measures the median of per-game p95s on complete games. Seller responses here come from the archived V9 histories. Independent full games are needed to measure how people or bots would respond to the alternative prices and whether changing the offers improves the win rate. [Qualification protocol](../PROTOCOL.md)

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
