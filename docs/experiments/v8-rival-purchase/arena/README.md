# Rival purchase decisions in four-player games

The primary test compares the combined trade and road/spending policy with release `89209e3d` on 96 new physical boards. The trade-only and road/spending-only policies play the same assignments. All 384 native games use matched decks, turn-indexed rolls and thefts. Each of four seats plays twelve peer tables and twelve mixed tables. Stock rotates through the same seat and opponent field on each pair. The assignments and the 96-board reserve are disjoint from the 8,162 layouts recorded at the release. [Preregistered protocol](PROTOCOL.md) · [Complete assignments](assignments.json)

**All four policies won the same 26 of 96 boards.** The combined policy changed three game histories. It declined two offers that would immediately finance a rival settlement and changed one purchase into a paid road followed by its named settlement. It won 16 of 48 peer games and 10 of 48 mixed games, matching stock in both fields. The three changed histories fell below the four-change gate and produced zero net wins. The independent reserve stayed closed. [Primary outcomes, field breakdowns and intervals](screen-summary.json) · [Matched decisions and terminal outcomes](screen-games.jsonl.gz)

| Policy against the same native stock games | Focal wins | Different histories | Wins gained / lost |
| --- | ---: | ---: | ---: |
| Combined | 26/96 | 3 | 0 / 0 |
| Trade component | 26/96 | 2 | 0 / 0 |
| Road and spending component | 26/96 | 1 | 0 / 0 |

Every stock outcome had zero paired focal-win difference, so the empirical bootstrap interval is 0 to 0 percentage points. Under independent draws from this board mix, zero flips in 96 gives a one-sided 95% upper bound of 3.07% on the frequency of either a gained or lost focal win. A small win-rate effect remains unresolved. Both trade changes occurred on mixed tables. The purchase-order change occurred on a peer table. The combined policy made no outgoing-offer override and never switched one paid road directly to another in this sample. [Native stock game histories](screen-stock.jsonl.gz) · [First differing actions and offers](screen-games.jsonl.gz)

On 811410070, stock could settle site 5 immediately. The combined candidate paid for road 3 and settled site 3 on turn 17, then returned to settle 5 on turn 29. Stock left 3 open until an opponent built next door at 2 thirty turns later. The focal seat won both games, finishing on turn 69 with stock and 81 after changing its destination. [Forecasts and fate of both sites](site3.json)

## Which offers actually threatened a destination?

Stock received 473 offers on 90 of the 96 screen boards and accepted 26. After 19 of these accepts, the proposer bought a settlement on that turn. Only two purchases took or blocked any site reachable by the focal seat in one additional road, and none closed an already-connected focal site. After stock’s 447 refusals, proposers still settled on 33 of those turns. Four of those settlements closed a focal site reachable in at most one road, including one site already connected. Each count uses the public roads, buildings and remaining pieces at the moment of the offer. The counts cover all geographically available sites and include sites stock may never have intended to buy. [All offers and local site closures](stock-offers.jsonl.gz) · [Counts](stock-offers-summary.json)

We selected the two accepted offers with an actual site preemption after the fact and replayed each game with only that reply reversed. This holds the board, deck, prior purchases and rolls fixed. The current candidate’s public-information guard recommended declining both offers in those stock positions.

| Fresh board | Native trade and threatened site | Predicted risk before → after giving the card | Settlement turn if accepted / declined | Eventual focal points if accepted / declined |
| --- | --- | --- | --- | --- |
| 811410023 | Supply sheep. Seat 1 settles 6, closing 7. | 0% → 52.4% | 31 / 35 | 6 / 6 |
| 811410033 | Supply brick. Seat 3 takes 0. | 0% → 78.6% | 17 / 21 | 5 / 6 |

In both games, refusing bought exactly one more focal turn before the same opponent settled the same vertex. The first refusal transferred the eventual win from seat 1 to seat 2. The second left seat 1 as the winner. The focal seat won zero games in either branch. [Public forecasts, common native prefixes, target occupancy and final scores](exposed-offers.json)

## How often the forecast ran

A second observer replayed the combined candidate on the first 16 assigned boards. It counted 43 menus with competing sites across all sixteen. The road/spending policy made 187 supported rival forecasts at 33 different decisions. The trade policy considered 102 outgoing offers and four incoming offers that stock would have accepted. It reached the forecast on 19 distinct trade decisions, making 38 supported before/after price estimates. The candidate rechecked its stored route after 188 public network changes and changed the intended target or path on four of those updates. The combined candidate made zero explicit trade, road or spending overrides on these sixteen games. The coverage check compares each complete action trace with the corresponding main result. [Coverage by decision, call and board](coverage-summary.json) · [Board-level evidence](coverage.jsonl.gz)

## Reproduction

The native collector uses unmodified release players and the established four-player match and chance-tape helpers. The older evaluation loop had an assertion for an earlier trade identity. On two previously published boards, a compatibility wrapper delegated every decision to release v8, and the older loop produced the same complete action/offer sequence, rolls, deck and terminal results as the new collector. [Native comparison and release identities](reference.json) · [Reference verifier](reference.py)

A controller correction expanded the stock safeguard to include all remaining road costs when the incumbent could purchase a second site in the same turn. The first launch had returned only a progress count when stopped. It produced no candidate journal. All 288 challenger games restarted against the same 96 native stock games, assignments, thresholds and opponents. [Initial source registration](freeze-initial.json) · [Correction and source diff](correction.json) · [Evaluated source hashes](freeze.json)

The command below creates a disposable checkout of the pinned release and copies just the registered candidate and arena into it. Change `check` to `replay` to replay one peer and one mixed assignment under all four policies. The `run` option regenerates the complete experiment and checks the published journal contents. [Runner](reproduce.py)

```sh
.venv/bin/python docs/experiments/v8-rival-purchase/arena/reproduce.py check
```
