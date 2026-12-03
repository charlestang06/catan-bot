# Reproduce the replay comparison

Run from the repository root. Use the project Python environment with the Catanatron revision in [continuation-protocol.json](continuation-protocol.json). The frozen policy archive contains the working-copy code actually evaluated. The SHA-256 of the compressed archive is 9576433c7dd66c5122f2b3743b17f2ed6acef60e51b0c140a4f9ddb707bfa7bc.

The two STAC source archives are already stored in the experiment worktree’s previous tournament data directory. To reproduce from another checkout, fetch the publisher’s exact releases. Both replay loaders check the source SHA-256 before using them. Attribution for the situated corpus is the STAC project and its authors under CC BY-NC-SA 4.0. The SQL is published in the GPL-3.0 StacSettlers repository. The actor-view and trade extracts here derive from those sources and retain their original use and attribution conditions. [Corpus and license](https://www.irit.fr/STAC/corpus.html) · [Gameplay database and repository license](https://github.com/sorinMD/StacSettlers/tree/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database)

```sh
experiment=docs/experiments/second-tournament-replay
data_dir=docs/experiments/tournament-replays-2026-12-02/data
run_dir=runs/second-tournament-replay
mkdir -p "$data_dir" "$run_dir/policy"
curl -fL --retry 2 -o "$data_dir/stac-situated-2018-05-04.zip" https://www.irit.fr/STAC/stac-situated-2018-05-04.zip
curl -fL --retry 2 -o "$data_dir/stac-human.sql" https://raw.githubusercontent.com/sorinMD/StacSettlers/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database/human.sql
tar -xzf "$experiment/policy-source.tar.gz" -C "$run_dir/policy"
export PYTHONPATH="$PWD/$run_dir/policy/src:$PWD/$experiment"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1

.venv/bin/python -m unittest discover -s "$experiment" -p 'test_*eval.py'
.venv/bin/python "$experiment/stac_native.py" --development --out "$run_dir/development.jsonl.gz"
.venv/bin/python "$experiment/stac_native.py" --roots "$run_dir/stac-roots" --out "$experiment/stac-planner-actions.jsonl.gz" --captures "$experiment/player-views"
.venv/bin/python "$experiment/summarize.py"
.venv/bin/python "$experiment/trade_diagnosis.py" --out "$run_dir/rebuilt-trade-diagnosis.json"
.venv/bin/python "$experiment/video_shapes.py"
.venv/bin/python "$experiment/stac_eval.py" --out "$run_dir/explicit-wire"
.venv/bin/python "$experiment/stac_native_trade_overlap.py" --out "$run_dir/native-proposals.json"
.venv/bin/python "$experiment/stac_native_replies.py" --out "$run_dir/native-replies.json"
.venv/bin/python "$experiment/continuations.py" --roots "$run_dir/stac-roots" --out "$run_dir/paired-reproduction" --jobs 4
.venv/bin/python "$experiment/verify_results.py" --repeat "$run_dir/paired-reproduction" --out "$run_dir/verification.json"
```

The player-view files are gzipped JSON Lines. Each row has a game ID, SQL before-state and action IDs, the source actor seat, an indicator for the strictly public prefix, and a serialized player-visible Observation accepted by `view_from_dict`. SQL actor seats start at zero. In the native files the first snake-draft seat becomes native player zero. Reported planner action rows use one-based snake seats. Join labels by game and SQL action ID. A tagged merged end-turn observation also incorporates the immediately preceding public, victimless robber move recovered from the wire log. Serialized observations exclude future events and opponent card identities. The price diagnosis reads the observed subsequent spend only for outcome analysis.

The native adapter records exact dice totals, canonicalizing the two dice when only the sum is available. Independent raw dice totals confirm every applied roll. The native referee recovers private purchases and steals from the participants’ before/after cards, then projects them using normal simulator visibility. SQL can contain both a masked development-card message and the actor’s actual card, so physical card counts are checked against the deck minus purchases and plays. Compound domestic negotiation is represented by the final executed exchange. Compound bank exchanges of a single outgoing resource at one verified rate are applied atomically with one public ledger update. Bundled discards are unscored and applied as referee transitions. No individual move or negotiation preference is inferred inside these compound actions.

Wall-clock latency and gzip file timestamps can vary between runs. Compare numerical scores, normalized decisions and terminal winners. The [paired experiment](stac-continuations/README.md) describes the eight chance domains, opponents, and matching procedure. The [capture instructions](CAPTURE.md) cover the public tournament viewer, while [video-events.json](video-events.json) records the independently viewed timestamps. The raw video-only states lack full hands and legal menus.
