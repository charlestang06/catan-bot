# STAC four-player Catan decisions, version 1

Twelve distinct human league boards yield 2,823 native actor snapshots, 38 explicit directed proposal observations, and 101 explicit voluntary reply observations. Five development games were used in the previous League 5 study. Seven other four-player competitive games form the held-out panel. A thirteenth previously used parser fixture is excluded from both. Whole games stay together across partitions. The same people could play multiple games, and the dates and formats reflect the historical research league. [Frozen game split](split.json) · [STAC corpus paper](https://aclanthology.org/L16-1432/)

| Partition | Boards | Ordinary snapshots | Verified ordinary engine actions | Verified post-roll windows, including later decisions in a turn | Completed domestic deals on those windows | Directed human proposals | Voluntary replies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Development](development/manifest.json) | 5 | 1,232 | 1,160 | 697 | 46 | 20 | 45 |
| [Holdout](holdout/manifest.json) | 7 | 1,591 | 1,517 | 900 | 56 | 18 | 56 |

Each partition has two gzip-compressed UTF-8 JSON Lines files. Join them by the unique `id`. The native state, wire offer and wire reply records use distinct IDs even when they share a SQL before-state. All seat numbers inside observations, offers and action records are zero-based in snake-draft order. `source_starting_seat` in the per-board manifest maps back to wire seating.

- `decisions.jsonl.gz` has the group, ID, decision kind, source event index, SQL action and before-state IDs, and the player-visible `observation`. The observable hand and development cards belong to the acting seat. Opponent information consists of public counts, pieces, public game state, actor-visible event history and the native resource belief tracker. A source-resolved hidden draw or theft is applied inside the referee only after its preceding decision. `strict_public_prefix` identifies the shorter prefix before the first historically ambiguous private outcome. `after_implicit_robber` marks the rare normalized end-turn frame.
- `labels.jsonl.gz` contains the historical choice and separately named fixed-policy reference outputs. For an ordinary decision, `human_action` is in the corresponding exact native menu when present. `phase` distinguishes setup, dice, robber, free road, and ordinary economic decisions. Some captures lack a defensible ordinary action, including domestic executions, compound exchanges and end-of-prefix records. See the field values before selecting a denominator. `planner_action` is the warmed historical v5 reference.
- On an ordinary rolled economic decision, `next_completed_domestic` is true or false when the next action is verified. True rows include the `next_offer` with terms oriented to the active seat. False means that a different action occurred next. It supplies no information about unrecorded negotiation or declined prices. Null means this label is unavailable. `deployment_window` identifies the current engine's first eligible proposal opportunity of the turn. `reference_offer` is the warmed v5 recommendation on the native state, which can be null when the model abstains.
- A `proposal` row is a real directed player request, with exact normalized observed terms and recipient in `human_offer`. Only wire/SQL joins with a verified actor hand, board, public fields and native-compatible legal menu are included. The window flag describes the native opportunity at that state. A `response` row has the same offered terms in the responding seat's observation and the observed binary answer in `human_accept`. A reply must map uniquely to a real outstanding offer and allow the recipient both legal choices. The five development games include one voluntary refusal and the seven held-out games include two.

The model should receive only the decoded pre-action `observation`. The source IDs and phase flags are metadata. Inputting labels, other actors’ exact hands or later observations would leak information. Group records by physical game for resampling. The seven test games are an evaluation panel already scored by this study. Preserve the split when reproducing the result and reserve new boards or events for future model confirmation.

## Reading a partition

From the repository root with the frozen engine environment and packed policy available, read both streams in order. [Frozen environment and engine setup](../../docs/experiments/second-tournament-replay/REPRODUCE.md)

```python
import gzip
import json
from pathlib import Path
from colonist_rl.adapters.observation_io import view_from_dict

part = Path("datasets/stac-decisions-v1/development")
with gzip.open(part / "decisions.jsonl.gz", "rt") as decisions, \
     gzip.open(part / "labels.jsonl.gz", "rt") as labels:
    for d, y in zip(map(json.loads, decisions), map(json.loads, labels), strict=True):
        assert d["id"] == y["id"]
        view = view_from_dict(d["observation"])
        if d["kind"] == "proposal":
            human_offer = y["human_offer"]
```

## Validation and regeneration

The exporter uses the pinned native board codec, chronological referee replay and explicit wire/SQL matching from the earlier study. It additionally cross-checks a Monopoly declaration against the wire request's resource, the public named announcement, the server's payout quantity, the action's aligned SQL state, and the observed transfer. This recovers two zero-payout moves in the new panel. The manifests list each game's source coverage and why its native prefix ends. Six held-out games reach the recorded terminal condition. The seventh source turns the seat over before a dice roll at SQL action 183, which is outside the native menu. The two truncated development games retain the prior study’s finite-bank exclusions. [Exporter](../../docs/experiments/trade-scorer-replay/export_corpus.py) · [Source-state audit](../../docs/experiments/second-tournament-replay/STAC-TRADES.md)

```sh
study=docs/experiments/trade-scorer-replay
run=runs/second-tournament-replay
export PYTHONPATH="$PWD/$run/policy/src:$PWD/$study"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
.venv/bin/python "$study/export_corpus.py" --partition development --output-dir runs/stac-dataset-rebuild
.venv/bin/python "$study/export_corpus.py" --partition holdout --output-dir runs/stac-dataset-rebuild
.venv/bin/python "$study/verify_corpus.py" --rebuild runs/stac-dataset-rebuild
```

## Attribution and data terms

The STAC Strategic Conversation project produced the 2018-05-04 situated archive with support from European Research Council grant 269427. Nicholas Asher, Julie Hunter, Mathieu Morey, Farah Benamara and Stergos Afantenos describe the corpus in their 2016 LREC paper. The publisher distributes the situated corpus under Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International. The STAC-derived adapted decision and label data in this directory retain that license. The transformation joins machine events to annotated play states, normalizes players to opaque seat indices, reconstructs the native acting-player view, filters ambiguous records, and adds derived labels and reference predictions. Chat text and participant names are omitted. The SQL cross-check uses the published StacSettlers human game database at the pinned commit below. That repository carries GPL-3.0; its SQL dump has no independent data-license statement in the inspected release. Both source digests are recorded in the split. [Original situated corpus](https://www.irit.fr/STAC/stac-situated-2018-05-04.zip) · [Corpus citation](https://aclanthology.org/L16-1432/) · [Original archive license](STAC-LICENSE.txt) · [Human SQL source](https://github.com/sorinMD/StacSettlers/tree/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database)
