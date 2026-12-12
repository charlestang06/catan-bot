# V13.1 on Colonist

This is an opt-in development candidate for the browser player. Both versions
use the [same runtime](../../docs/browser.md#run-v13-on-official-colonist),
2,048 visits, four inference threads, a serial tree and the released V13 buyer.
The version names here refer to that live configuration. The historical
V13.0.0 simulator release has a different search budget and offer generator.

## What changes

* The opening ranks legal sites using production, purchase access and reachable
  expansion. A second site has value when it can coexist with the first.
  Adjacent rival placements can close a site too. The estimate uses public
  roads, lumber and brick production, draft order and expected later picks.
  A settlement switch may cost at most one production pip.
* A funded contested road and settlement can take priority over a new trade.
  When one card short, a single threatened approach can justify a road after
  trading. The player recalculates routes from each observed board. It can
  spend on a city or development card instead of extending a blocked spur.
  A proven finish takes precedence.
* V13.1 reranks native proposals, keeps their audience and considers prices
  that fund purchases or contested expansion. The smoothed price weights
  use visible willingness at the original price from 13 development games.
  They cannot measure seller responses between recorded frames. The policy
  keeps a native two-card payment on close calls for a new point build.
  A one-for-two request must unlock a purchase, and the
  exact offer worker excludes further one-for-two requests at that unchanged
  position. The buyer excludes a partner who would gain a visible winning
  purchase unless we could win first. Other sellers stay eligible. Only
  guaranteed port stock can displace a matching domestic price.
* A continuously willing seller gets a buyer decision after one second.
  Unanswered invitations stay open for up to eight seconds. The player
  checks a visible price before withdrawing when the deadline passes.
* Replays identify the strategy and record the native move and selected move,
  price comparisons, race decisions and vetoes. An early race decision can
  bypass native offer search entirely.

## Replay checks

```sh
.venv/bin/python -m tools.audit_v13_1_replays runs/colonist-replays/*.review.json \
  --details runs/v13-1-changes.jsonl
```

The audit scores saved positions independently. It cannot reconstruct rival
reactions, native search after exclusions, or subsequent boards after a
changed move. Treat these as regression cases. Omit private archives from git.

To track actual payments in a new batch, run the following command once
per strategy. Select only ranked archives for a ranked comparison. The
reader filters by worker strategy even if the player reattached mid-game.

```sh
.venv/bin/python -m tools.audit_ranked_offers --policy v13.1 runs/colonist-replays/*.review.json
```

The original payment and revised payment columns are separate. Revised
payment matching requires a recorded buyer menu. Earlier archives lack it.

## Paired development comparison

The [manifest](development.json) defines a four-seat development block.
Compare transfers per invitation, wins gained and lost, third settlement timing,
rolls without an expansion site within one road while still on two buildings,
and latency. Use the same opponents, board, seat, deck, dice and indexed
steal streams. The shared simulator presents the public finite bank and
public discards. It has no browser timing, misclicks or hidden-bank estimates.
Each focal player uses a sampled rival allocation from its own observation.
The panel requires the pinned exact-offer worker and approved value service.

This small block checks execution and direction only. No version promotion
depends on it. A confirmation would need independent boards, frozen sources,
a prespecified paired interval and adverse-outcome thresholds. Keep board
2088120351 for smoke checks and 2088120352 for development only.

After configuring the native runtime, run the shared evaluator from the root.

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
.venv/bin/python -m catan_bot.v9_research \
  --manifest research/v13_1/development.json --output runs/v13-1-development \
  --cache runs/research-cache --workers 2
```

The two `colonist-` selectors are focal players only. Use a fresh output path
when changing source or manifest. The results map each arm to its cache file.
The simulator supplies public belief bounds, whereas the browser constructs
resource floors from the visible log and replies. The simulator does not
emulate the browser hand tracker. Decision latency excludes the offer and
buyer phases. The native receipt includes fallback and buyer-review counts.

## Second development panel

Use [followup.json](followup.json) and a separate output directory for boards
2088120353 and 2088120354. These two boards are reserved for development.
The same opponents and rules apply. The follow-up records original willingness,
counteroffers, payments at either price, unanswered invitations and buyer
timing. A single invitation can have both willing sellers and counteroffers.
Look for higher paid transfers per post without fewer paired wins. Check
purchase follow-through and expansion delays for regressions. This is still
a small exploratory comparison.

## Held-out check

The [held-out manifest](held-out.json) reserves four different boards for
16 paired seat assignments. Use the code at
`2d3f5b0c16042ceafff7f8bbbf270a6fdd830fc7` and the same environment, market,
opponents and step cap as the development panels. The source digest is
`6eff3646a0a59194aa1106fe0b9a4c294acd8b750ac291456cd3480d15095fa8`.
Use the exact-offer worker manifest `d689e63c92976c84`, Compact256 base
`9618a53b899998f7`, evaluator digest `75033e394e6c93c7` and buyer checkpoint
`65b3b44091e41871` (SHA-256 prefixes). The shared runner records the full
digests. Keep all board and seat assignments, including losses.

The directional check requires more paid trades per invitation across
all games, fewer stranded rolls, at least as many wins and no unresolved
games or unavailable scorer reviews. Count each invitation once even if it
elicits several sellers. Count both original and counter payments. Report
purchase follow-through, native fallbacks, third-site timing and latency
separately. For uncertainty, resample paired boards with all four seats
together, enumerating all 256 ordered samples of four boards with replacement.
Report the 2.5th and 97.5th percentiles of the paired changes using linear
interpolation. This four-board interval cannot establish ranking strength.
The check does not authorize changing the default policy.
