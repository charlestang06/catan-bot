# STAC League 5 trade decisions

Five four-player Season 2 league games supplied 56 explicit machine offers and 51 first replies to a specific offer by a specific recipient. Twenty direct proposals had compatible source and native legal menus, verified hands and an exact native before-state. With deployed player-visible resource beliefs and actions, the current planner matched 2/20 exact human proposals and the prior goal proposer matched 1/20. The paired five-game difference was +5.0 percentage points with a 95% interval from −11.1 to +30.8 points.

| Outgoing choice with native observations | Current v5 | Prior goal proposer |
| --- | ---: | ---: |
| Proposed among 20 direct human offers | 9 | 3 |
| Matched ordered baskets | 4/20 | 2/20 |
| Matched baskets and partner | 2/20 | 1/20 |

The count-only observation ablation reversed the exact-match ordering. V5 matched 0/20 and the prior proposer matched 3/20. The whole-game interval for that difference of −15.0 points ranged from −23.1 to 0.0 points. The uniform affordable offer baseline uses one or two cards for one and averages over eligible partners. It would match 0.210 of the 20 proposals in expectation.

| Voluntary response with native actor-visible history | Current v5 | Card-count rule | Always accept |
| --- | ---: | ---: | ---: |
| Accepted among 44 actual accepts | 41/44 | 42/44 | 44/44 |
| Rejected when the recipient explicitly refused and could pay | 1/1 | 0/1 | 0/1 |
| Agreement over all voluntary replies | 42/45 | 42/45 | 44/45 |

Current minus card-count reply agreement was 0.0 points, with a 95% interval from −6.4 to +5.4 points. The samples cover five games played in 2012 by overlapping groups of players. These descriptive intervals measure variation across the five games and do not support a claim about winning strength. Only one affordable refusal was observed. Silence, a cleared offer and a second click on the same rejection were excluded. The sample is conditioned on humans offering or explicitly responding, so it cannot measure the frequency of unsolicited or missed opportunities in live play.

In game 2, wire line 1574, the actor held one wood, two sheep, two wheat and two ore. The human offered one sheep for one ore to source seat 3. With deployed public history, v5 offered one wood plus one sheep for ore to seat 1, and the prior proposer abstained. With the count-only observation, the old policy matched the human exactly and v5 offered two sheep for ore to seat 1. All three prices would fund a city if accepted. Wire seat numbers run from 0 to 3.

## Evidence and eligibility

The cohort, corpus hashes and frozen policy identity are in `stac-freeze.json`. The source ZIP and SQL records were joined independently by the entire hex layout, token arrangement and all sixteen ordered setup pieces. All 387 turn/seat groups and every ordered publisher action marker matched. The script uses the most recent preceding SQL anchor, the wire's current phase and the first request in each request/echo pair. All scored pre-states agree with the actual wire through that decision on road and building locations, robber location and all four public resource totals. Development holdings use a public buy/play ledger reconciled to the remaining deck and corrected SQL card counts. Actor inventory is additionally verified against private own-hand telemetry or an unbroken prefix of actor-specific resource updates. Sixty-five of the 66 eligible choices had direct recent own-hand chat telemetry. One used the trace. The chat text and opponents' resource composition are not policy inputs. [Situated game and dialogue corpus](https://www.irit.fr/STAC/stac-situated-2018-05-04.zip) · [Publisher’s SQL snapshot](https://raw.githubusercontent.com/sorinMD/StacSettlers/8185c5e8fb3d8feee5557e83d398423d92d9cc38/database/human.sql) · [Publisher’s state-write rules](https://github.com/sorinMD/StacSettlers/blob/8185c5e8fb3d8feee5557e83d398423d92d9cc38/src/soc/client/SOCReplayClient.java)

A normal outgoing opportunity requires a rolled owner's turn and a single targeted offer. The two native policy calls are fresh proposals on that state. The intersection with native action semantics includes end-turn and every affordable, geometrically legal road, city, settlement and development purchase. Source JSettlers bank trades can combine units or undo an exchange. Eligibility excludes possible maritime or unsupported development menus. Of the 36 omissions, 27 had a possible maritime trade, five a possibly playable old development card, one a prior bank trade allowing undo, two unverified public card counts, and one unverified own hand. This choice coverage is narrow by design and conditional on recorded human dispatch.

The wire-only recipient test matches fresh `PlannerPolicy.act` output to the logged response to an open targeted offer. The exact conditional native menu is accept or reject when the recipient can pay. Source players could negotiate, delay their response, or ignore offers using other controls. Three of the four explicit refusals were unaffordable and two recorded accepts lacked independently verified all-seat public card counts. The audit excludes these five rows from voluntary-response performance and reports them in the compressed decision file.

Public board geometry, seat identities, scores, piece stocks, current robber, awards, resource counts, actor resources and development holdings enter the observation. The wire-only ablation uses the resource model’s count-only opponent fallback. The native sensitivity supplies the deployed actor-visible ledger, events and recipient policy state. Wire projections preserve source seat IDs 0–3, whereas native projections map the first setup actor to seat 0 and retain clockwise order. The isolated ablation also removes beliefs and events from the native mask while preserving native seat IDs. Human negotiation language stays outside both policy representations. Outcomes of unchosen prices and partners remain unobserved. These results are independent of the TwoSheep dataset.

## Reproduction

Run from the worktree root with the frozen source extracted into `runs/second-tournament-replay/policy/src`. The script hashes the policy source tar and both original archives, processes only the five frozen game names, and emits a JSON summary plus anonymized per-decision JSONL. The files record proposer and reply timings. Timings vary by machine and run.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runs/second-tournament-replay/policy/src:docs/experiments/second-tournament-replay .venv/bin/python docs/experiments/second-tournament-replay/stac_eval.py --out docs/experiments/second-tournament-replay
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runs/second-tournament-replay/policy/src:docs/experiments/second-tournament-replay .venv/bin/python -m unittest discover -s docs/experiments/second-tournament-replay -p 'test_*eval.py'
```

## Native public-history sensitivity

All 20 eligible direct wire proposals also joined a unique native observation at the very same SQL before-state. The comparison verified acting seat, turn owner, own hand, own development cards, every field in all four public player records, terrain, dice, port endpoints, pieces, robber, ordinary actions and trade partner menu after rotating the starting seat. The historical human offer remained the label, independently of the next SQL action. The exported player-view predictions matched the previously logged native recommendations on every row.

| Inputs, same 20 offers | V5 dispatched | V5 terms | V5 exact | Prior dispatched | Prior terms | Prior exact |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native player-visible beliefs and events | 9 | 4 | 2 | 3 | 2 | 1 |
| Same native observations, removing only beliefs and events | 9 | 4 | 0 | 9 | 6 | 3 |

With the deployed observation, the paired difference in exact agreement was +5.0 percentage points, with a whole-game 95% interval of −11.1 to +30.8 points. Of 17 rows at the first native proposal opportunity of the turn, the current policy matched one exactly and the prior policy matched zero. One of the 20 records preceded the first ambiguous private chance outcome in its game. The other 19 observations used the historical, referee-resolved private outcomes to advance the game before projecting only what the acting player could see. The source offers no comparable outcome for an alternative proposal.

In game 4, wire line 1400, the current policy with history matched the human's brick-for-sheep exchange and source-seat-3 partner. Removing beliefs and events preserved the price but changed the predicted partner to source seat 2. The per-decision comparisons, deployment-window flag and public-only-prefix flag are in `stac-native-trade-overlap.json`.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runs/second-tournament-replay/policy/src:docs/experiments/second-tournament-replay .venv/bin/python docs/experiments/second-tournament-replay/stac_native_trade_overlap.py --out docs/experiments/second-tournament-replay/stac-native-trade-overlap.json
```


## Native explicit recipient replay

Of the 46 independently verified voluntary wire replies, 45 joined an exact native SQL before-state. One additional actual accept fell outside the verified native prefix. All source proposers were the active player in the other 45. For each, an ephemeral clone received the actual historically directed offer, exposing the recipient’s own verified hand, board, public resource beliefs and history and two affordable native choices. The warmed planner, carried through ordinary decisions in the game, and a fresh default policy agreed on all 45. The native and count-only versions made identical choices on those 45 rows. Adding the extra wire-only accept produced 43/46 agreement for both the count-only planner and the card-count baseline. The single eligible refusal remains the limiting observation for response calibration.

The replays with recipient probes reached the same SQL endpoints as the independently run native replays. One of the 45 overlapping responses precedes the first ambiguous private outcome in its game. The remaining 44 followed referee-resolved historical outcomes with only the recipient projection passed into the frozen policy. The per-decision results and all exclusions are in `stac-native-replies.json`.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=runs/second-tournament-replay/policy/src:docs/experiments/second-tournament-replay .venv/bin/python docs/experiments/second-tournament-replay/stac_native_replies.py --out docs/experiments/second-tournament-replay/stac-native-replies.json
```
