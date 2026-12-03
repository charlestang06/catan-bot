# Catan replay datasets

The versioned files below can be read directly from a fresh checkout. Pick a dataset by the information available at the time of a decision.

| Data | Coverage | What can be evaluated |
| --- | --- | --- |
| [STAC decisions v1](stac-decisions-v1/README.md) | 12 four-seat league games. 2,823 ordinary actor views, 38 directed proposal views and 101 explicit voluntary reply views. | Exact legal actions and a seat's own cards at each verified decision. Observations and historical choices are in separate files. The frozen split assigns five games to development and seven to evaluation. |
| [STAC gameplay v1](stac-gameplay-v1/README.md) | 60 distinct boards, 14,430 public snapshots and 14,496 recorded actions. 45 of those games also have wire logs with 6,461 trade messages, including echoes and clears. | Public state transitions, opening sequences and negotiation timelines. The trade links identify the last verifiable public state where available. |
| [Champs Season 35 Division 1](../docs/experiments/tournament-replays-2026-12-02/REPRODUCE.md) | 105 tournament boards, 840 settlement placements, 840 setup roads and 42,570 post-setup events. | Legal opening alternatives, public builds, completed trade terms and outcomes. Hidden cards, unexecuted offers and midgame legal menus are unavailable. |
| [Catan Community December 2023](../docs/experiments/second-tournament-replay/CAPTURE.md) | A catalog of 15 linked tables and time-stamped broadcast evidence from two tables. | A small, separately sourced check on trade shapes. The available clips have partial actor information. |

The 12 STAC decision games are included in the 60-game archive. Only two of the 56 held-out reply labels are refusals. Use the whole-game split for historical comparisons and reserve fresh games for future model selection. The [trade scorer and spending study](../docs/experiments/trade-scorer-replay/RESULT.md) reports which models were already evaluated on this split.

For cross-league evaluation, the [post-trade build labels and predictions](../docs/experiments/trade-build-value/human-transfer/README.md) join 46 development and 56 held-out completed STAC exchanges to the first observed build or turn end. For counterfactual trade analysis, the [matched gameplay study](../docs/experiments/trade-build-value/RESULT.md) includes simulated outcomes for alternative offers and a separate sample of identical positions where the focal player could pass.

For fitting trade decisions directly to wins, the [send/pass development archive](../docs/experiments/trade-pass-value/model/README.md) covers 152 simulated choice positions from 96 boards. Each record includes the acting player's pre-offer observation, intended recipient and price, sampling weight, and wins after sending or passing on four matched future tapes. The [independent 64-board panel](../docs/experiments/trade-pass-value/holdout/README.md) uses two tapes and is reserved for evaluation. The distinct full-game panels measure the effects of repeatedly applying the resulting rule. [Test on the published v6 planner](../docs/experiments/trade-pass-value/RESULT.md)

The STAC files omit player names and free-form dialogue. Each dataset card documents projection, upstream attribution, source hashes and deterministic rebuild commands. The situated corpus is credited to the STAC project under CC BY-NC-SA 4.0. The separate SQL source comes from the pinned StacSettlers repository. [Corpus paper](https://aclanthology.org/L16-1432/) · [Included STAC license](stac-decisions-v1/STAC-LICENSE.txt) · [SQL source](https://github.com/sorinMD/StacSettlers/tree/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database)

Use Python 3.11 or later to retrieve the two original publisher files when rebuilding the extracts. The downloader validates their size and SHA-256 before installing them in the ignored archive directory. Reading the committed datasets requires no downloads.

```sh
python3 datasets/fetch_stac_sources.py
```
