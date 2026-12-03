# Released v7 and v8 with learned pricing

Both released defaults won **88 of the same 256 four-player games (34.38%)** with learned pricing. They won 37/128 against three protected-price v7 planners and 51/128 against the v7 planner and two specialists. All 256 full public action-and-offer traces, native terminal scores, offer statistics, dice and winners agreed exactly. The paired v8 win difference was zero in both fields. The 20,000-sample paired bootstrap returns zero throughout because every observed pair agrees. Rare positions can still distinguish the releases.

This version comparison was specified after the v8 pricing panel had been scored and after v7 promoted learned pricing to its default. It reuses that panel's 256 board, seat, opponent and chance assignments. The v7 focal agent came from release `573b42d98b75102823757a00f51c996b799903a0` with its standard constructor. The v8 source came from `131bbf4b41c8772835444bd641c121237bd24290`. These scores describe simulated play. [Follow-up protocol](PROTOCOL.md) · [Win counts](summary.json)

The integrated v8 release also replayed all 512 v8 games, explicitly selecting learned and protected pricing while holding the opponents at their archived protected prices. The two policy choices reproduced the complete original records, including the exact sequence digests for public actions and offers. These 512 replays verify the released implementation. They reuse the primary experiment's observations and sample size. [Original pricing experiment](../README.md) · [v8 verification](v8-verification.json) · [v7 source and digests](v7-verification.json) · [v7 game journal](v7-learned.jsonl.gz)

The public `simulate` and `evaluate` commands sent the same focal offers with default and explicit learned pricing on the seeded check, and explicit protected pricing issued no learned fallback offers. The JSettlers robot worker also reproduced the archived replies to all five requests, including the rotation of a real league offer and protection of a winning hand. [JSettlers replies](jsettlers-verification.json) · [Worker check](../../v7-trade-promotion/release/adapter.py)

## Reproduction

Run these commands from the repository root with its locked Python environment. The two temporary worktrees select the original game sources independently from the evidence directory. Their source manifests, the shared opponent/chance helpers, the original board schedule and the archived v8 journal are verified by SHA-256.

```sh
release_scratch=$(mktemp -d)
git worktree add --detach "$release_scratch/v7" 573b42d98b75102823757a00f51c996b799903a0
git worktree add --detach "$release_scratch/v8" 131bbf4b41c8772835444bd641c121237bd24290
study=docs/experiments/v8-pricing-at-scale/release/run.py
.venv/bin/python "$study" v7 --checkout "$release_scratch/v7" --workers 5
.venv/bin/python "$study" v8 --checkout "$release_scratch/v8" --workers 5
.venv/bin/python "$study" score
```

The score command also works directly on the supplied journals. A new empty directory supplied to `--cache` runs fresh games. Each worker uses the selected checkout's planner, native engine binding and single-window match driver. The shared test loop supplies the frozen seats, specialists, development deck and chance streams, validates every action and offer, and compares terminal native points with the players' individual observations.
