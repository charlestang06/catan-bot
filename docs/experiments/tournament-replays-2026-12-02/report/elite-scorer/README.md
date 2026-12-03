# Opening scorer readout

All 105 Season 35 Division 1 games passed the board, seat, setup-road and grant checks, yielding 840 legal settlement menus. The human first pick more often agreed with the highest-pip site. On the return, the recipe scorer more often chose the human site.

| Picks | Menus | Expected pip top-choice hits | Expected recipe top-choice hits | Human pick in four-site shortlist |
| --- | ---: | ---: | ---: | ---: |
| First settlement | 420 | 137.37 | 102.50 | 302 |
| Return settlement | 420 | 133.72 | 168.50 | 342 |
| Both | 840 | 271.08 | 271.00 | 644 |

These expected hits split score ties uniformly. The next ordinary recipe candidate covered 29 additional human first picks beyond the four, while the targeted fifth covered 11. Exact agreement with the frozen first-site nominations was 103/420 for the recipe, 118/420 for the funded four, 111/420 with the ordinary fifth and 114/420 with the targeted fifth. More human first sites entered the candidate set than were selected by its ranking rule.

## Reproduce

From the unpacked study directory containing `report/` and `data/`, set `catan_repo` to a Catan Agent checkout at revision `7a0c0c5419fa5a4c62e25a2b6ae13321452c0848` with its locked Python environment. The command recomputes every game in the canonical archive.

```sh
catan_repo=/path/to/colonist-rl
"$catan_repo/.venv/bin/python" report/elite-scorer/score.py data/champs-s35-d1.jsonl.gz \
    --repo "$catan_repo" --jobs 4 --funded --out opening-scores.json
```

`--funded` adds the original experiment's first-settlement nominations for all four arms. `--limit 1` checks the known hand-transcribed fixture. Compressed and plain JSONL inputs use the same SHA-256 of the uncompressed bytes. An optional `--reuse` can use the same scorer's earlier JSON from an identical prefix of the input. The runner checks the policy revision, scorer mode, earlier input hash and equality of each cached opening's fields.

The runner drops winners, final scores and post-setup events before passing a game to the scorer. It aligns snapshots after the fourth and eighth settlement–road pairs to infer settlement order. It checks standard geometry and ports, return-site grants, the settlement-distance rule and every setup road. Each scored view contains the public board and draft prefix, the acting seat's hand and exact legal menu. The comparison uses every passing complete draft, independently of terminal outcomes. An exclusion table lists failures. The known hand-transcribed fixture must agree on all eight positions, roads, menus, pip ranks, recipe ranks, actual recipe selections and shortlist membership.

The pip count sums the standard dice-probability dots at the proposed site. The recipe comparator values the resulting resource mix, a plausible later complement, ports, expansion and early affordability. Both ranks count the legal choices that score strictly higher plus one. Pip ties are common. The inclusive top-k admits every site tied at the cutoff, so the JSON also gives expected hit counts when the remaining slots are assigned uniformly among tied sites.

The four-site shortlist contains the project's distinct raw, pip, recipe and frontier nominees. The ordinary fifth is the highest remaining recipe candidate. The targeted fifth is the remaining candidate with greatest funded expansion value under the prior simulated draft model. Its nomination and its selection are measured separately. The experimental arms describe the underlying first-site nomination before seat four's pair reorder. Each return is scored from the human opening actually observed. These are agreement measurements on one season of tournament play. Measuring the effect of replacing a choice requires matched gameplay experiments.
