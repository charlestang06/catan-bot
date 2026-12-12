# Optional real Playwright transport

`catan_bot.adapters.colonist.browser` supplies Playwright Chromium page control for the
user-requested web player. Importing it starts no browser and needs no Playwright
installation. Using `PlaywrightSession` explicitly opens a browser. The transport
uses public screenshot, mouse, locator, and browser lifecycle APIs; it does not
use private game APIs, bot-evasion settings, or existing browser sessions.
The original `catan_bot.browser` import remains an identity-preserving alias.
Shared capture/calibration and the physical-photo reader are separate modules;
see [adapter boundaries](adapters.md).

Install the optional dependency and Chromium in the environment that will run it:

```sh
python -m pip install -e '.[browser]'
python -m playwright install chromium
```

A headed browser with an isolated context is the default:

```python
from catan_bot.adapters.colonist.browser import PlaywrightSession

with PlaywrightSession() as session:  # Defaults to https://colonist.io/.
    page = session.page
    transport = session.transport
    capture = session.capture("captures/colonist.png")
    print(capture.image_path, capture.metadata_path)
```

An existing synchronous Playwright `Page` can instead be injected directly:

```python
from catan_bot.adapters.colonist.browser import PlaywrightTransport

transport = PlaywrightTransport(page, timeout_ms=10_000)
png_bytes = transport.screenshot()
visible_text = transport.read_visible_text()
# A caller that has established a valid UI target can use transport.click(x, y).
```

`PlaywrightTransport` implements the existing `BrowserTransport` protocol.
It also provides additive
`drag(start_x, start_y, end_x, end_y, *, steps=10) -> None`, described by the
opt-in staged executor's `DragBrowserTransport` protocol. The original
BrowserTransport does not require drag. Coordinates must be finite nonnegative
real numbers, excluding booleans; steps must be a positive nonboolean integer.
Drag uses public `Mouse.move`, `down`, `move(..., steps=steps)`, and `up` calls.
It captures the current allowed origin and checks connection and that exact
origin before and after every mouse operation. A partial failure attempts
release only on the original connected allowed origin, preserves the original
exception even if cleanup fails, and issues no further move/drop on a changed
origin. Public mouse calls do not have individual timeout arguments; drag has
the same synchronous-call wall-clock limitation as click.

Screenshots use PNG bytes for the current viewport. Text uses only the rendered
body's `inner_text`; cookies, storage, hidden game state, and session tokens are
not inspected. `capture(output_path, metadata_path=None)` writes the screenshot
and a JSON sidecar containing its SHA-256, visible text, timestamp, and origin.
URL paths, query strings, fragments, and credentials are not copied to metadata.
The sidecar is explicitly `verified=False`; it is capture evidence, not an
invented board observation or automatic annotation.

The current page must stay connected and use `https://colonist.io` or a loopback
fixture host (`localhost`, `127.0.0.1`, or `::1`). Unknown origins, `file:` URLs,
credential-bearing URLs, disconnected pages, and invalid screenshot output are
rejected. The origin is checked before and after captures/text and after clicks;
redirected captures are rejected before files are written. This is an operation
boundary, not a general browser request firewall.

`PlaywrightSession(url=..., headed=False, timeout_ms=...)` can run a headless
fixture. Passing `user_data_dir="/explicit/profile/path"` is the only way to opt
into persistence. No profile directory is discovered or reused automatically.
Browser launch, navigation, screenshots, and visible-text reads use a finite
10-second timeout by default; the page also receives default action/navigation
timeouts. Playwright's public `Mouse.click` method has no individual timeout
argument, so this wrapper does not claim a hard wall-clock deadline for a stalled
browser connection. It does not move synchronous Playwright objects across
threads. A process-level watchdog is appropriate when a hard execution deadline
is required.

Exiting the session closes its context, browser, and Playwright driver. Failed
launch/navigation paths attempt every acquired cleanup and preserve the original
failure. `close()` is idempotent. Closing an injected transport closes its page,
while session cleanup owns the context and browser.

## Connecting the guarded adapter

The browser watcher can play one configured seat from a local game's rendered
observations and controls. It waits while another seat acts, checks the same
decision on a fresh read before any input, and waits for a changed decision
after posting an offer or marking willingness. An ambiguous result stops
the watcher.

```sh
python -m catan_bot.adapters.colonist browser http://127.0.0.1:8765/0 \
  --seat 0 --policy v9
```

Use a local page that serves the rendered fixture format described below.
The example URL is the test fixture's address.

## Official Play vs. Bots

`solo --play` attaches to a guest match in Chrome and checks the visible roster
for one guest and three bots. It reads the board directly from the canvas
renderer and reads hands, trade offers, and controls from the rendered page.
Gameplay uses no screenshots. A separate diagnostic command saves an opening
image and its visible-text metadata:

```sh
python -m catan_bot.adapters.colonist --capture captures/official-opening.png
```

Add `--inspect-board` to print the public turn prompt, player and bank counters,
and the decoded board from that capture. The board decoder recognizes the
Classic base theme's tiles, number tokens, harbors, and standard piece colors.

To exercise the built-in opening reader with a policy, run

```sh
python -m catan_bot.adapters.colonist --play-opening --policy v9 \
  --attach 9222 "$colonist_match_url"
```

The command requests four verified commits in the guest's opening. The watcher
checks the public counters against board occupancy, reads starting resources
from the guest inventory, and checks the selected target's confirmation before
each commit.

Use `solo --play --policy v9` to exercise the built-in reader beyond setup.
The normal-turn path covers dice, placement controls, funded maritime trades,
development-card purchases, forced discards, turn passing, and robber placement
with a victim chooser. The policy can still select shared hexes. If a legal
placement leaves the guest's production open, the policy skips productive
hexes that block only the guest. A discard stages the policy's individual card
choices before a single confirmation and verifies the bank and game-feed
receipt afterward. Visible terminal results require the game-end prompt and
the winner's verified score.
For player trades, the watcher uses the policy's quote and partner hooks.
Colonist displays the proposal to the bots at the table. Finalization is
restricted to the policy's intended audience and requires a willing marker on
the same visible row, the exact hand delta, and a matching game-feed receipt.
The watcher can withdraw that exact row if no intended bot becomes willing.
Incoming acceptance and rejection use the policy's reply decision. A reply
marker or closed panel acknowledges the click, while settlement requires the
matching receipt and exact hand change. If the site leaves an unchanged offer
unmarked after a rejection, the watcher reports the missing acknowledgment and
retires that row. For a bot offer the policy rejects,
the watcher evaluates a one-card price adjustment or substitutes funded
payment when the original is unaffordable. It edits the original row's
counter draft and confirms only while that row still matches. A fresh feed
entry must name the intended bot and both exact baskets before the watcher
reports a post. A transfer also requires the cards to move and a distinct
payment receipt. If the original expires, the watcher can close the draft
when it verifies the original draft and its close control.

The watcher can evaluate a bot's counter while the guest's original proposal
is open. A fresh, named counter receipt must match a unique visible row from
a bot in the original audience. The policy evaluates the revised terms and a
settlement requires the exact hand change and payment receipt. The watcher
checks for an eligible acceptance of the original price first. A counter the
policy declines is left alone while the original proposal can still resolve.
If Colonist refuses the original proposal with **No one has wanted resource**,
the watcher can close the verified draft and resume the turn.

Local fixtures cover these paths, both unfunded draft layouts, a changed
inventory, expiration before and during confirmation, and misaddressed or
unrelated receipts. Bot counteroffers and counter settlements still need
verification in an automated official match.

The built-in reader also stages Knight, Monopoly, Year of Plenty, and Road
Building. It checks the visible resource choices before confirming, uses the
current bank to enumerate Year of Plenty, and uses the remaining road supply
when placing free roads. Card execution and the terminal path have local fixture
coverage, including one road left and one resource left across the bank. Those
two edge cases still need verification on the live site.

Complete Colonist's browser verification if it appears while starting the
match. The full-game command prints the winner and verified score at game end.
It reports an incomplete game if it reaches the action or idle limit first.

### Open-ended player trades

Colonist's question-mark card represents a wildcard in a player offer or
counteroffer. The adapter retains the named cards and wildcard count for
each side, including mixed prices such as one ore plus one wildcard. The
rendered offer keeps its original row and parties. A fresh wildcard post in
the game feed records proposed terms only. A face-down card elsewhere in
the feed still represents undisclosed information.
[Colonist trade guide](https://blog.colonist.io/improving-the-colonist-trade-system/#open-ended-trading)

The policy receives ordinary five-resource baskets. A separately verified
concrete price must preserve every named card and fill exactly the number
of wildcard slots. Eligibility and available payment still need the
current hand, and settling a trade still needs exact payment evidence.
The attached watcher can continue evaluating exact rows beside a wildcard
row. Automatic wildcard replies and settlement need a verified binding to
the site's concrete selection controls.

### Attach to a match you started

From the repository root on macOS, run:

```sh
./scripts/catan-play
```

The launcher uses `uv` and opens Colonist in a dedicated Chrome profile
that keeps your sign-in between runs. Sign in if needed, start a four-player
bot game, and press Enter in the terminal once the board is visible. The
watcher attaches to the single visible game tab and plays with V13. Complete
the [V13 setup](#run-v13-on-official-colonist) before running the launcher.
Pass `--policy v9` to use V9.
Close the dedicated Chrome window when you finish.

#### Manual Chrome setup

On macOS, open a separate Chrome window with a new profile and a debugging
port on loopback. This gives local processes access to that browser, so keep
the profile dedicated to Colonist and close the window when the run ends.

```sh
colonist_browser_profile=$(mktemp -d)
open -na "Google Chrome" --args \
  --user-data-dir="$colonist_browser_profile" \
  --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222 \
  https://colonist.io/
```

To start a standard four-player bot match from an already open Colonist
lobby, run the CLI with the exact lobby URL:

```sh
python -m catan_bot.adapters.colonist --play --policy v9 \
  --attach 9222 https://colonist.io/
```

With one Colonist game tab open in a Chrome session already listening on port
9222, run:

```sh
python -m catan_bot.adapters.colonist --play --policy v9
```

Use `--policy v13` to play with V13. The older `solo` subcommand still works.

The watcher finds the tab by its game URL and visible board, then resumes
from the current position. Set `CATAN_BOT_CHROME_PORT` or pass `--attach PORT`
if Chrome listens on another port. If multiple games are open, pass
`--attach PORT MATCH_URL --resume` to choose one. The watcher verifies the
four-seat roster and leaves Chrome open when it exits. Chrome must already
have remote debugging enabled on the selected port.

Both `--play` and `--play-opening` use Chrome's rendered board objects and
visible page controls. They read both in one browser call and take no
screenshots, including while verifying actions.
The watcher uses repeatable pauses of 75–150 ms for regular inputs and state
reads. Trade controls are clicked as soon as the visible game state verifies
the next step. `--action-pause` overrides the regular state-read pace.
Attached play keeps checking the selected action through temporary browser or
renderer delays. It retries a gesture when Chrome fails before dispatch, and
can reselect an opening target or build tool when fresh frames show the
selection cleared. Once a purchase, trade submission, or confirmation may
have reached the game, the watcher looks for the outcome before doing anything
else. An explicit `--idle-timeout` also limits how long the watcher waits
between verified action steps or for the final receipt.
To plug another model into the same watcher, pass
`--model-factory package.module:create_policy` in place of `--policy v9`.
The factory receives the seat ID and returns a policy with
`act(observation) -> Action`. The watcher also uses optional policy hooks
for offering a trade and choosing a partner.
Use `--resume` to attach after the first placement. Resume requires a settled
position with open drafts and board confirmations cleared. During Road Building,
the watcher can resume any remaining placements when the visible feed identifies
the card play and the preceding roll. If a watcher resumes on the guest's turn,
it waits until the following guest turn to play held development cards because
their purchase timing is unknown.

Attached V13 full-game play opens the takeover panel after a 12-second
verification stall by default. Use `--handoff-after SECONDS` to change the wait.

```sh
python -m catan_bot.adapters.colonist --play --policy v13 \
  --handoff-after 12 --attach 9222 "$colonist_match_url"
```

A stall in verifying the next step or action receipt
opens a takeover panel in the same tab. The watcher keeps the session open
while you use Colonist's regular controls. Read the intended action and check
what the game has already accepted before repeating any input. Once the
position is settled, click **Resume bot**. The watcher refreshes the same
board and guest seat before taking control again. An explicitly configured
`--idle-timeout` also prompts for a handoff in this mode. The handoff wait for
a trade reply, counteroffer, finalization, or bank trade is capped at three seconds.

The CLI records `human_handoff` and `human_resumed` events and reports the
number of interventions at game end. Assisted games should be identified as
such when measuring unattended reliability. The site's own turn clock keeps
running during the handoff.

An attached V9 run on official Colonist verified opening placement, paid roads,
settlements and a city upgrade, a development-card purchase, a forced discard,
Knight and Monopoly, robber victim selection, incoming trade settlement, outgoing
proposals and finalization, and posting counteroffers. The CLI verified a
10-point guest win. A second attached match verified Road Building, resuming
a remaining free road, and another 10-point guest win. Both runs included
watcher restarts.

Earlier screenshot-based Chrome trials verified both opening settlements and roads, dice,
paid roads and settlements, a city upgrade, a development-card purchase,
a Knight play, maritime and bot trade settlement, a posted counteroffer, and
a five-card discard on the official site. The trial included watcher restarts
and reached eight points before the connection dropped and the site returned
to the room. It exposed differences from the fixtures in Retina scaling,
stacked card counts, building controls, award icons, and drafts that stay open
after a trade or counteroffer. The board-only regression captures include road
junctions, city silhouettes, dimmed terrain around a selection, a robber beside
a road, a production marker obscuring a settlement, and a trade obscuring a
harbor. A second match verified the full opening, incoming bot trade
settlement, a complete Knight and robber sequence with a choice of victims,
and a Year of Plenty draw that funded a road. The watcher earned Largest
Army and reached eight points before another reconnect interrupted the run.
This trial also included watcher restarts.

With a calibrated screen reader installed, the same watcher and policy loaders
used by the local fixture are available.

```sh
python -m catan_bot.adapters.colonist \
  --reader-factory my_colonist_reader:create --seat 0 --policy v9
```

Here `create()` is an application-provided factory. Its result implements
`read(screenshot: bytes) -> StagedCapture`, including the SHA-256 digest of
the input screenshot and action bindings in browser viewport coordinates. Seat
IDs come from that reader. This extension path is for custom screen readers.

The built-in attached watcher verifies actions against both the rendered board
and the page's visible counters and receipts. It stops when evidence for an
action is ambiguous or when the site loads an unsupported renderer.

### Run V13 on official Colonist

Use the [V13 release guide](../website/v13.md) to restore the V13.0.0 evaluator
and install its Compact256 worker, checkpoints, and value service. Set
`COLONIST_V13_EVALUATOR`, `COLONIST_COMPACT256_PACKAGE`,
`COLONIST_COMPACT_MODELS`, and `COLONIST_COMPACT_VALUE_BIN` as in that guide.
Set `COLONIST_COMPACT256_OSP_BRIDGE` to the release kit's
`src/colonist_rl/adapters/osp_catanatron` directory.

If the trade scorer files are missing, live V13 uses Compact256's native trade
choices and records `model_unavailable` in the replay policy identity.
The browser also accepts the verified local rebuild with the original
value-checkpoint hash and service manifest
`705b3e642588a26f783af9fa8a50005708fc021badcf7fb22dd14cbb791bb375`.
Replays identify that service as `browser-rebuild`. The historical V13
evaluator still checks the original service fingerprint.
Attached V13 uses 2,048 visits per native search, with four inference threads
and serial tree selection. The replay policy identity records the visit and
inference thread budgets.

The opt-in V13.1 candidate uses the same installation and search budget.
Run it on an attached board with the following command.

```sh
uv run python -m catan_bot.adapters.colonist --play --policy v13.1
```

Use `bridge --policy v13.1` to keep Chrome connected across worker reloads.
The V13 default stays available for comparisons. V13.1 checks opening
routes for competition, favors funded builds in urgent races, and compares
the proposed price with alternatives that preserve a purchase. Its offer
scores use historical settlement frequencies as rough estimates. See the
[comparison protocol](../research/v13_1/README.md) for the evidence and limits.

To keep a regular Chrome window attached while editing the adapter, enable
**Allow remote debugging for this browser instance** at
`chrome://inspect/#remote-debugging` and then run:

```sh
uv run --extra browser python -m catan_bot.adapters.colonist bridge
```

Approve the Chrome connection once. The bridge defaults to V13. It can wait
in the Colonist lobby and attach when a match opens, with up to 30 seconds for
the board to load. The V13 worker verifies its native engine before waiting
for a match and keeps that process for the opening. Use `--match-url MATCH_URL`
to select a match explicitly.
For Chrome started with a debugging port, use `bridge --chrome-port 9222`.
Use `bridge --repeat` to queue another match after each verified final score
and start the next worker on the same Chrome connection.
Repeat mode restarts the worker once per match if an action is blocked before
any input is sent. After the next game is queued, it retries a transient
attachment failure up to three times. With replay recording enabled, it writes
a `*.review.json` file alongside each finished replay while the next worker runs.
The report includes missing turn receipts, action waits, development-card
decisions, and recorded settlement alternatives for review.

After editing the code, enter **r** in the bridge terminal. The worker waits
for a verified action boundary with no unresolved input, trade, or draft.
The bridge then starts a fresh worker on the same match and Chrome connection.
After a verified game end, enter **r** to wait for another match on that connection.
Enter **q** for a graceful stop. If a worker exits on an error, the bridge
keeps Chrome attached so you can fix the error and enter **r**. Only the worker
reloads. If Chrome itself disconnects, start the bridge again.

The worker reports its wait state every five seconds while reading the board
or verifying an action. The bridge worker defaults to a 12-second action
verification limit. With `--no-handoff`, the worker can recover an unresolved
placement when the expected piece is visible. For other unresolved actions,
it waits for a different opponent turn. It checks the board and seat before
continuing.

Pass worker options after `--`, for example `bridge -- --no-handoff`.

For a direct run against a Chrome instance started with a debugging port:

```sh
python -m catan_bot.adapters.colonist --play --policy v13 \
  --idle-timeout 95 --attach 9222 https://colonist.io/
```

The watcher uses Compact256 for moves, complete discard baskets, offers,
and seller replies. When bots quote a revised price, the released V13
buyer can compare the available original and revised prices with passing.
The adapter derives rival hand hypotheses from the visible bank, card counts,
and funded offers. The native worker and scorer receive these hypotheses
along with the guest's own hand. At game end the CLI reports the number of
native decisions, searches and fallbacks, along with counts of buyer reviews.

During setup, the preview shows Compact256's actual settlement or road
selection as soon as the policy returns it. The board planner compares other
legal placements using production pips, resource coverage, scarcity, and
expansion. For the second settlement it also shows starting cards and any
new resources the site adds to the first. Road comparisons name the best
open settlement site one more road away in each direction.

The **Next turn** card shows a board planner's goal while the guest waits.
It names a settlement site, city upgrade, or Longest Road route and shows what
the whole project still costs. The planner compares production and funding
over several turns and keeps the destination when alternatives are close.
It forecasts the builds in order and, when another project looks fundable,
suggests what to pursue with the first project's new production and the
remaining cards. Timing comes from 32 hypothetical dice sequences over six
future turns. The forecast omits trades and changes by opponents.
At the guest's roll prompt, a separate Compact256 search can show a build or
bank trade it would make with the current hand after the roll. The card hides
during trade offers and dialogs. Use `--no-next-turn-preview` to hide it.

Attached V13 shows **Est. win chances** for all four players after each distinct
verified position. The Compact256 value service averages estimates across
plausible hidden inventories and runs separately from action selection.
The preview uses the latest verified board, so moves between readable frames
can share a snapshot. The value service must be installed to show estimates.
Use `python -m catan_bot.adapters.colonist archive PATH --win-odds` to export
the saved estimates, keyed to the verified frame version and revision.

An official four-seat V13 run verified a 10-point guest win after watcher
restarts. It verified paid building, domestic trades, maritime trades, a
complete discard, robber victim choices, Knight, and both free roads from
Road Building. The released value service also scored a saved trade menu
containing both an original price and a counteroffer.

Add `--trade-audit` to log new guest trade payments observed in the
game feed. Action results separately record whether a submitted offer was
posted, acknowledged, or verified as paid. This captures payments reported
after the watcher has moved on from an offer.

Attached play logs the adapter and policy decision menus by default. Each menu
includes the development cards marked fresh, visible card controls, and any
card already played that turn. Use `--no-decision-audit` to disable these logs.

### Durable attached-game replays

Attached play writes a local replay journal to `runs/colonist-replays/` by
default. Use `--replay-dir DIRECTORY` to change the location or `--no-replay`
to disable recording. Bridge worker reloads continue writing the same match
journal. The worker syncs it at observable turn boundaries and converts it
to a verified `.jsonl.gz` after the final score. An interrupted match keeps
its readable `.jsonl` journal, including all complete records.

The archive includes the rendered game feed, verified observations, action controls,
policy selections, staged inputs and outcomes. Frame records indicate whether
the bank and development deck counts were visible. For V13 the archive also records
the exact native and trade scorer requests and replies, the installed model
identities, and the source revision and working-tree fingerprint. Raw
capture evidence is saved for blocked or ambiguous actions and handoffs.
The recordings contain the guest's hand and the model's sampled worlds.
Sampled worlds are estimates of hidden information.

```sh
uv run python -m catan_bot.adapters.colonist archive PATH
uv run python -m catan_bot.adapters.colonist archive PATH --gameplay
uv run python -m catan_bot.adapters.colonist archive PATH --events
uv run python -m catan_bot.adapters.colonist archive PATH --native-wire
uv run python -m catan_bot.adapters.colonist archive PATH --search-depth
```

With a depth-enabled Compact256 worker, `--search-depth` prints one record per
native search with the visit count and the mean and maximum depth across visits.
Action depth counts simulated actions, including dice rolls. Turn depth counts
simulated end-turn actions from the root. The older pinned worker and decisions
that bypass the tree produce no depth records. See the
[native worker instrumentation](experiments/v12-release/README.md#search-depth-logging).

The wire export preserves initialization and requests in order for each
worker. It supports rerunning a decision with the recorded model inputs.
Outcomes after an alternative move require a simulator because a live
archive only contains the path the match actually took.

The [opt-in staged executor](colonist-staged-execution.md) can use a policy and
reader-supplied click or drag stages for placement, ordinary turns, robber and
development-card decisions, and trade flows. It requires complete verified UI
evidence for every gesture. The original one-click API is also available.

```python
from catan_bot.adapters.colonist.execution import BrowserAdapter

with PlaywrightSession(url="https://colonist.io/") as session:
    adapter = BrowserAdapter(
        transport=session.transport,
        reader=verified_reader,
        calibration=calibration,
        controls=exact_controls,
        enabled=True,
        authorized=True,
    )
    # Execute only after the reader/calibration represent this current UI.
    # refreshed = adapter.execute(current_observation, legal_action)
```

Unit tests use an injected fake Page to verify the real API call boundary, host/connection checks,
capture output, isolated/headed defaults, explicit profiles, and failure cleanup.
A separate opt-in smoke test starts a loopback HTML fixture and actual Chromium:

```sh
CATAN_BOT_BROWSER_SMOKE=1 python -m pytest -q tests/test_browser.py -k optional_local_html
```

It skips when the package or Chromium executable is unavailable. The default
test run skips this browser test, and the fixture test does not contact Colonist.

## Verified Chromium execution

On November 4, 2026, the real Chromium fixture test was enabled and executed:

- Playwright 1.64.1; Chromium 156.0.8078.4.
- Browser module: **19 passed**, no skips.
- Full suite with Chromium enabled: **167 passed**, no skips.
- Coordinate clicking, visible-text changes, PNG capture, and different
  before/after screenshot hashes were verified on a loopback page.

The installed Chromium runtime for this run is at
`/private/tmp/catan-bot-browsers`. The following command reproduces it in this
local setup after installing the `browser` extra:

```sh
CATAN_BOT_BROWSER_SMOKE=1 PLAYWRIGHT_BROWSERS_PATH=/private/tmp/catan-bot-browsers \
  uv run --extra dev --extra browser pytest -q
```

For a durable standard installation, run `uv run --extra browser playwright
install chromium` and omit `PLAYWRIGHT_BROWSERS_PATH`. Generated evidence is in
`runs/browser-tests/`: before/after PNGs, visible-text sidecars, and
`chromium-evidence.json`. This confirms the transport works with real Chromium;
it does not establish a completed Colonist walkthrough. See
[live walkthrough status](browser-walkthrough-status.md).

A subsequent manual CUA walkthrough completed a 10-point guest-bot victory in
67 turns. Its [control reference](colonist-controls.md) records the observed
multi-stage gestures, private VP display, automatic awards, and remaining checks.
The local browser-game fixture exercises the staged executor with a policy.
The site's canvas and dialogs still need a native verified reader for policy
play on Colonist.io.
