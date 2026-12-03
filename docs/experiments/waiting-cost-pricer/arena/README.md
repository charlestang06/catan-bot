# The waiting-cost pricer in complete games

Released v8 won **49/128** fresh simulated boards (38.3%). Both the waiting-cost pricer and the previous safety rule won **51/128** (39.8%). The pricer gained two focal wins and lost none against v8, a **+1.56 percentage-point** difference with a paired 95% bootstrap interval of **0.00 to +3.91**. The screen required at least +2.00 points, or three net wins at this panel size. The pricer met the other three conditions. **Keep the pricer opt-in and leave the 384 reserved confirmation boards unplayed.** The opponents in this experiment were simulator policies. [Screen results and gate decisions](screen-summary.json) · [All 384 game records](screen-games.jsonl.gz)

| Opponents | Boards | Stock wins | Safety wins | Priced wins | Priced minus stock, pp (95% interval) | Priced minus safety, pp (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 64 | 17 | 17 | 17 | 0.00 (0.00 to 0.00) | 0.00 (−6.25 to +6.25) |
| V8, ore–wheat–sheep and port specialists | 64 | 32 | 34 | 34 | +3.13 (0.00 to +7.81) | 0.00 (−6.25 to +6.25) |
| All boards | 128 | 49 | 51 | 51 | +1.56 (0.00 to +3.91) | 0.00 (−3.91 to +3.91) |

Only two paired tables changed winners between stock and priced, both in the mixed field. The zero-width peer interval follows mechanically from zero observed focal win flips on those 64 boards. The pricer changed 13 table winners against safety, gaining four focal wins and losing four. Safety changed 15 table winners against stock, gaining six focal wins and losing four (pooled +1.56 points, −3.13 to +6.25). The earlier safety study estimated −0.59 points against stock on its separate 512-board confirmation. [Earlier confirmation](../../v8-conditional-settlement/arena/README.md)

## Which choices changed

The eligible settlement-versus-card menu arose on 57 boards. The pricer returned a quote for every one and bought a card six times (10.5% of opportunities, 4.7% of all boards). Safety bought 37 times. On the four decisions where both bought the card, both policies gained the same two wins over stock. Each of the two priced-only purchases preserved the existing opponent winner. The 33 safety-only purchases traded four focal wins for four losses against settling immediately. All three policies followed the same game on the 71 boards without an eligible decision. [Decision records](screen-games.jsonl.gz) · [Quote analysis](prices.py)

| Safety choice | Priced choice | Boards | Stock wins | Safety wins | Priced wins |
| --- | --- | ---: | ---: | ---: | ---: |
| Settle | Settle | 18 | 9 | 9 | 9 |
| Settle | Buy card | 2 | 0 | 0 | 0 |
| Buy card | Settle | 33 | 18 | 18 | 18 |
| Buy card | Buy card | 4 | 1 | 3 | 3 |

Five of the six priced deferrals eventually reached the exact vertex. Three did so by the second following own turn. On the sixth, the focal player built next door and permanently closed its original site. Safety recovered 34 of 37 exact sites, 29 within two own turns, and closed the remaining three itself. Across the 39 distinct boards where either player bought a card, the pricer predicted an average 83.1% probability of recovering the site by that deadline. It actually happened on 30/39 (76.9%). That comparison covers only positions where at least one policy chose a card. [Full records and site outcomes](screen-games.jsonl.gz)

## What the pricer saw

The two spending orders are scored in additional victory points averaged over the current turn end and the next two own-turn ends. On the six card purchases, the model valued card-first at **1.415** versus **1.285** for settling first. On the 51 settlements it valued card-first at **0.895** versus **1.345** for settling first. Waiting cost an estimated **0.86 resource cards** on average in the purchase group and **1.09** in the settlement group. The estimated incremental port value averaged zero and 0.038 near-term points respectively. In all six card purchases the Knight was the highest-valued or joint-highest card face. These estimates describe the choices made by the pricer. [Quote analysis from the journal](prices.py)

- **First gained win, mixed board 997783025.** On turn 50, seat 0 could settle vertex 24. Waiting cost an estimated 1.03 sheep. The public Knight and victory-point draw probabilities were 45% and 25%, and the modeled two-turn site recovery probability was 90%. The card line still priced at 1.510 points versus 1.301 for immediate settlement. Safety also chose the card. Both recovered vertex 24 on turn 58 and won 10–9. The stock line ended on eight focal points.
- **First card purchase, peer board 997783008.** Safety declined after estimating 13/32 paths with safe two-turn recovery at vertex 20. The pricer assigned a 50% chance to a Knight and estimated 0.58 brick and 0.33 sheep forgone. It favored card-first 1.306 to 1.216, with 52.5% modeled recovery. Seat 0 actually built vertex 20 three own turns later. Seat 3 won either way.
- **First settlement retained, peer board 997783000.** Both rules saw a high chance of recovering vertex 37. The pricer accounted for an estimated 0.52 brick and 0.15 wheat lost while waiting and valued settlement at 1.354 versus 0.905 for the card. The safety player bought the card and closed vertex 37 by settling next door three own turns later. Seat 1 won in all arms.
- **Second gained win, mixed board 997783063.** The pricer estimated 92% two-turn recovery of vertex 11 and favored card-first 1.653 to 1.498. The player then settled vertex 10 on its next turn, closed vertex 11, and won. Immediate settlement finished on six focal points. The outcome illustrates why site recovery and game wins need separate checks. [Matched purchases and winners](screen-games.jsonl.gz)

## Method

The comparison uses the deployable `PlannerPolicy(waiting_cost=True)`, the earlier safety and resource-recovery policy, and released v8. Each board is played independently from setup with each focal player. The other seats, starting deck, turn-indexed dice, steals and learned trade prices are matched. All agents execute their own subsequent actions and trade responses. Exact settlement delivery is measured until a player settles on the original target, another settlement permanently excludes it, or the game ends. [Registered protocol](PROTOCOL.md) · [Earlier safety rule](../../v8-conditional-settlement/policy/README.md)

The scorer checks every board's assignment, chance tapes, scores and decision records. The live runner also checks that each move is an original legal action and each offer is publicly valid. It verifies the common action/offer prefix up to every card substitution and full stock equivalence for each policy that retains the stock move. The replay command independently regenerates games on the specified sample and compares their full records, including action/offer digests, purchases and winners. The controls command checks stock and safety against four previously recorded off-panel assignments. [Runner and scorer](run.py)

The first source receipt captured the pricer before a pre-play review of Knight timing and settlement trade choices. No board from this screen or the confirmation set was played under that receipt. The 512 scheduled layouts were distinct from 2,843 earlier or parallel-development layouts. [Pre-review receipt](prelaunch-freeze.json.gz) · [Full schedules and source hashes](freeze.json)

During the first screen, code review found that Python's optimized mode could skip the initial simulated purchase payment because the code called it inside an assertion. The delivered version always executes that payment. Both screen runs used ordinary Python. We completed the original screen, froze the corrected source against the same schedules, and played all 384 games again. The two 506,414-byte uncompressed journals matched byte for byte, including all public quotes, purchases, trade/action digests, site outcomes and winners. Both runs contribute the same 128 boards to the evidence. [Parity verification](source-parity.json) · [Original scored source](original-screen-scorer.py.gz) · [Original study lock](original-screen-freeze.json.gz) · [Original score](original-screen-summary.json.gz)

Run from the repository root with the locked project environment.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
script=docs/experiments/waiting-cost-pricer/arena/run.py
.venv/bin/python "$script" controls
.venv/bin/python "$script" score
.venv/bin/python "$script" replay
.venv/bin/python "$script" play --workers 5
.venv/bin/python docs/experiments/waiting-cost-pricer/arena/prices.py screen
```
