# Public replay frame acquisition

The source programs read only the visible TwoSheep classic replay UI, using the same board, piece and event readers as the Season 35 archive. Point-in-time observations are stored under `runs/second-tournament-replay/{development,highlight,supplemental_final}/<id>.json.gz`. An anonymous visitor to the current site was asked to sign in. The publisher-linked classic catalog listed the archived development game, but its replay screen stayed on “Loading...” through a 90-second attempt. The fresh guest collection yielded zero held-out point-in-time files. The exact access evidence and frozen missing IDs are in [replay-access.json](replay-access.json).

With Python Playwright and Chromium installed, run these commands from the repository root. The first uses only an offline synthetic page, and the next two use normal public guest navigation. Supply `--chromium-executable` to use an existing Chromium binary.

```sh
python docs/experiments/second-tournament-replay/capture_smoke.py
python docs/experiments/second-tournament-replay/capture.py --development --out runs/second-tournament-replay
python docs/experiments/second-tournament-replay/capture.py --manifest docs/experiments/second-tournament-replay/manifest.json --out runs/second-tournament-replay
```

By default each replay stores frame 0 and all adjacent frames through 100 or the end, whichever comes first. `--all-frames` requests every public step. `--only=-REPLAY_ID` selects one frozen table. `--origin` can select the current or officially linked classic site. The normalizer checks that each slider step advances once, preceding event history remains a prefix, the initial placement frames have the expected counts, and the full end log agrees with the captured prefix. Files are written atomically and validated on resume.

- Each consecutive pair of `frames` supplies the before- and after-positions. The new row’s `addedEvents` is its observed label. It belongs after the decision. The terminal score table, winner and future actions likewise stay outside policy inputs.
- `buildings` contains sprite keys and integer vertex coordinates. `roads` uses doubled midpoint coordinates as in the Season 35 archive. `robber` is the hex center under the visible robber glyph when its position can be matched, or null.
- `scoreboard` reads only explicit public labels for VP, number of resource cards and number of development cards. It does not expose the composition of opponents’ hands. `activeSeat` and `ownHand` remain null unless a live view can establish the seat and its information boundary. The published collector currently leaves both fields null.
- `offers` captures recognizable public negotiation rows, with seat, recipient and resource legs when explicit. Executed trades are retained separately as events. An empty offers list conveys no rejection label.
- `events`, `scoresBySeat`, `winner`, `sliderMax` and the opening snapshots use the existing Season 35 schema. Exposed private development draws, discarded cards and stolen card types are excluded.

The offline Chromium smoke checked a moving robber, seat-mapped public score labels, explicit offer terms, end-to-end DOM privacy masking and prefix integrity. Live board, hand and trade coverage for the second tournament remains unverified.
