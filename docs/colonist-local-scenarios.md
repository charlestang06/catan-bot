# Test Colonist gameplay scenarios locally

The saved manual walkthrough reached victory in 67 turns and records the
important controls and stage changes. A second completed 67-turn game is
available in Colonist's official replay viewer, with opening and final-score
checkpoints recorded in the expanded replay archive.
[Official replay](https://colonist.io/replay?gameId=272997144&playerColor=3)

Repeatable local scenarios exercise those behaviors. The local
referee supplies cards, rules, and legal choices, and its browser fixture
renders its own controls. Each scenario starts at a known position, so a rare
card or trade outcome does not depend on appearing in a single live game.
[Walkthrough evidence](browser-walkthrough-status.md) · [Observed controls](colonist-controls.md)

The [December live decision replays](colonist-edge-cases.md) add separate
checkpoints for counters, discard selection, dev-card timing, and both port
rates. Use those receipts alongside the repeatable local fixture tests.

| Scenario | Local check |
| --- | --- |
| Snake-order setup through a winner | Five seeded browser scenarios verify every commitment, card conservation, and the winner shown in the page. Two expose the bank and three keep it hidden. Eight additional games run all four seats through the JSON adapter, retry every decision, and feed each resulting archive back through the V8 replay command. |
| Builds, dice, discards, robber, and development cards | The seeded matches exercise those legal actions through rendered controls and check their effects against the referee. Separate robber positions verify both movement without a victim and theft from the selected seat. |
| Road Building with one or two pieces left | A mature card opens free placement. Each edge commits directly. Running out of pieces ends the placement phase and restores **Roll Dice** with the hand unchanged. |
| Year of Plenty with a depleted bank | A completely empty bank offers no play. With one card total the local referee offers a single draw. The tests cover two cards of the same type, two different cards, and an empty brick pile with other resources available. Each legal draw respects the bank counts and restores **Roll Dice**. Colonist's live picker required two choices when other resources were available. [Live replay](colonist-edge-cases.md#forced-actions-and-development-cards) |
| Maritime trade | The seeded match includes 2:1 and 3:1 port exchanges and 4:1 bank exchanges. It checks the chosen resource baskets and changed hand for each exchange. |
| Domestic trade | A separate browser scenario posts a funded offer, verifies unchanged hands when the recipient accepts, and settles only when the proposer confirms that partner. |
| Withdrawn and replaced offers, counters | The JSettlers Web smoke checks cover these cases for its own referee. The Python seat worker uses binary replies. |
| Agent integration | The V9 seat worker runs over JSON Lines from opening placement to a winner with the local multi-recipient market. |

The test cases cover base four-player Catan. Additional cases for award loss,
every eligible-victim pattern, and the exact behavior of Colonist's
simultaneous offers would need dedicated scenarios and evidence from that
version of the game.

## Capture a local run

In the project Python environment, enable the browser scenarios. The trace
archives contain loopback network entries, rendered DOM snapshots, and browser
screenshots. Omit `CATAN_BOT_BROWSER_CHANNEL` if you use Playwright's Chromium
instead of a system Chrome installation.

```sh
CATAN_BOT_BROWSER_GAME=1 CATAN_BOT_BROWSER_CHANNEL=chrome \
  CATAN_BOT_BROWSER_TRACES="$PWD/runs/colonist-local-traces" \
  python -m pytest -q tests/test_colonist_browser_game.py
```

Open an archive with `python -m playwright show-trace /path/to/trace.zip`.
Set `CATAN_BOT_BROWSER_SCREENSHOTS=0` to retain DOM and network trace records
without screenshot frames in the trace.

To save the eight referee recordings with complete player-visible legal
menus, use a new output directory.

```sh
CATAN_BOT_REFEREE_REPLAYS=/path/to/replays \
  python -m pytest -q tests/test_colonist_seat.py -k four_seats
```

The referee exports contain committed actions, normalized observations, and
events. The browser traces additionally contain rendered HTML and gestures.

Use [JSettlers browser Practice](jsettlers-walkthrough.md) for an interactive
game against the bot. Use the [seat worker](colonist-seat.md) to test the
server-side integration and decision protocol.

## Export every action and legal menu

Run the exporter on a saved local fixture trace to recover the exact choices
without relaunching the browser or regenerating the game.

```sh
python -m catan_bot.adapters.colonist.trace_actions /path/to/trace.zip \
  --output /path/to/actions.json
```

Each record includes the acting seat, the pre-decision observation, the
complete ordered menu at `observation.observation.legal_actions`, the
zero-based `action_index`, and the selected `action`. Target selection and
confirmation appear in `gestures` under one decision. The record also includes
the after-version, newly visible events, and whether the action was committed
or pending. The export includes the SHA-256 of the source trace archive.

The 339-decision match has 2,200 legal-action entries across its menus. Its
fixture uses the standard move menu. For domestic trades, export the separate
offer scenario, which records posting, willingness, and payment. The
recipient's legal menu includes both accept and reject, and that recording
takes the accept branch.

## Run a seat policy on recorded decisions

Use the Colonist adapter's `replay` command for every model. It accepts a
Playwright trace, a saved action export, or a bundle with `local-actions/`
exports. For a Playwright trace it verifies the recorded gestures and
receipts first. `replays[].choices` gives the adapter's chosen index into the
original menu and whether it matches the recorded action. Each decision uses
its saved position, so subsequent frames still follow the original
playthrough. Pass `--model-factory module:callable` to use a custom model
without changing the replay or the game protocol.

```sh
python -m catan_bot.adapters.colonist replay /path/to/trace.zip \
  --policy v9 --output /path/to/review.json
```

V8, the V9 variants, the pinned V10.0.0 ladder, and both V11 variants each
returned legal moves for all 352 saved action menus. These include the full
game and the separate cards, robber, and trade cases. The seat worker's quote
and partner-selection hooks have separate tests.

For V11, V12, or V13, use a matching release evaluator and its model
installation. With V11 you can use the archived views directly or supply the
referee seed to verify the reconstruction. V12 and V13 require the seed. The
adapter rebuilds the local referee and checks each recorded position, legal
menu, and receipt before querying the model. For the 339-move fixture the
seed is 7. Exact V12 and V13 reviewed the seven Road Building, free road, and
Year of Plenty decisions. The factual replay includes discards. Querying a
native discard decision requires a full discard basket.
[V12 release](https://github.com/charlestang06/catan-bot/releases/tag/v12.0.0) ·
[V13 release and restore instructions](https://github.com/charlestang06/catan-bot/releases/tag/v13.0.0)

In the expanded archive, V11 reviewed all 2,768 saved referee decisions.
V12 and V13 each reconstructed all 1,379 moves across the four new browser
games and queried their native worker on 16 development-card decisions.
When a replay shows bank counts, the adapter checks them against the
reconstructed referee ledger.

```sh
python -m catan_bot.adapters.colonist replay /path/to/full-game-actions.json \
  --policy v13 --seed 7 --release-root /path/to/restored-evaluator \
  --release-python /path/to/release-venv/bin/python
```

Use `--decision` to select particular recorded decision numbers and
`--limit` to cap policy queries. The saved Colonist trade has one original
payment and no payable counter. V13's separate release verifier reproduced
385 published buyer menus, and the restored evaluator passed its 17 market
tests. The browser archive has no complete V13 buyer-scoring transcript.
[Published buyer evidence](https://github.com/charlestang06/catan-bot/releases/tag/v13.0.0)

The live **Place 1 Road** screenshot has a verified annotation of the board,
hand, and nine highlighted edges. Its IDs are local to this replay. Use the
image with its matching annotation to ask either V8 or V9 to choose an edge.
[Live screenshot](assets/colonist-edge-cases-2026-12-08/road-04-first-edge-committed.jpg) ·
[Observation annotation](assets/colonist-edge-cases-2026-12-08/road-04-first-edge-committed.annotation.json)

```sh
CAPTURE=docs/assets/colonist-edge-cases-2026-12-08/road-04-first-edge-committed
python -m catan_bot colonist-review --policy v9 \
  --annotation "$CAPTURE.annotation.json" --screenshot "$CAPTURE.jpg"
```
