# Reproduce the tournament archive audit

The season index was collected on December 2, 2026, New York time. Read the [scope and results](RESULT.md) before selecting decision labels. Run the examples from the directory containing this file. Set `catan_repo` to the Catan Agent checkout with the policy source at revision `7a0c0c5419fa5a4c62e25a2b6ae13321452c0848`. The spatial audit and source checks use the standard Python library. The scorer uses the project's locked environment.

## Local files

- [Season catalog](report/manifest.json) contains 105 public replay IDs in page order and their score totals.
- [Championship game facts](data/champs-s35-d1.jsonl.gz) contains the catalog as its first JSON line, then one game per line in catalog order. Prefix an ID with `https://twosheep.io/replay/` to inspect it in the viewer. The integer coordinate system and privacy treatment are in the [schema](report/elite-collector/README.md).
- [Opening labels and event summaries](data/champs-s35-d1-openings.jsonl.gz) contains 105 analyzed records in ID order. [Opening scorer readouts](data/champs-s35-d1-scores.json.gz) includes all 840 scored decisions, along with per-seat and per-pick summaries.
- The repository includes the three Season 35 files above and the [STAC public trajectories and verified actor views](../../../datasets/README.md). The [source downloader](../../../datasets/fetch_stac_sources.py) retrieves the original situated ZIP and human SQL into this directory when a source rebuild is needed. Their shared games are identified by board and dice layout. The SQL audit reads the file as text. [Source URLs and checksums](report/stac/result.json)
- The [checksum manifest](CHECKSUMS.sha256) covers the source downloads, stored extracts, report and collector. The dashboard derivative from the Colonist 43k investigation can be refetched at the exact commit and content hash in its [audit](report/external/colonist_archive_audit.json).

## Replay the analysis

Use an output directory of your choice. The paths below put new results under the project's ignored runs directory.

```sh
catan_repo=/path/to/colonist-rl
out="$catan_repo/runs/tournament-replay-verification"
mkdir -p "$out"
python3 "$catan_repo/datasets/fetch_stac_sources.py"
shasum -a 256 -c CHECKSUMS.sha256
python3 report/elite-analysis/audit.py data/champs-s35-d1.jsonl.gz \
  --fixture "$catan_repo/docs/experiments/competitive-opening-2026-12-02/d1/replay.json" \
  --out "$out/champs"
cmp report/elite-analysis/summary.json "$out/champs/summary.json"
"$catan_repo/.venv/bin/python" report/elite-scorer/score.py data/champs-s35-d1.jsonl.gz \
  --repo "$catan_repo" --jobs 4 --funded --out "$out/opening-scores.json"
python3 report/stac/audit_stac.py data/stac-situated-2018-05-04.zip data/stac-human.sql > "$out/stac-summary.json"
cmp report/stac/result.json "$out/stac-summary.json"
```

The saved scorer JSON includes the checkout's Git revision. An unchanged policy checked out at a later documentation commit may emit a different revision string.

## Collect another season

In an environment with Python Playwright and its Chromium browser, give the indexer the tournament URL published by the organizer. The URL below reproduces this season. The collector validates existing files on resume. The index visit and game visits use the public viewer. No keys or private endpoints are required.

```sh
python report/elite-collector/index.py 'https://twosheep.io/games?to=Champs-Season35-Div1' --out "$out/catalog.json"
python report/elite-collector/index.py --verify "$out/catalog.json"
python report/elite-collector/collect.py "$out/catalog.json" --out "$out/replays" --limit 1
python report/elite-collector/collect.py "$out/catalog.json" --out "$out/replays"
python report/elite-collector/collect.py "$out/catalog.json" --out "$out/replays" --verify-only
python report/elite-analysis/audit.py "$out/replays/games" --catalog "$out/catalog.json" \
  --fixture "$catan_repo/docs/experiments/competitive-opening-2026-12-02/d1/replay.json" \
  --out "$out/fresh-audit"
```

The independently hand-checked Season 35 game provides a cross-check whenever it appears in the input. The feature-level checks show failures and exclusions explicitly. Different events can use different boards, player counts, or rules. [Collector and index controls](report/elite-collector/README.md) · [Recover the STAC downloads](report/stac/README.md)
