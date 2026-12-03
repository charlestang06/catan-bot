# Choosing when to buy a card before settling

Keep released v8. On the **512 fresh confirmation boards**, stock won **162**, the selective player won **159**, and unconditional card-first won **155**. Selective gained 19 wins and lost 22 against stock. Its difference of **−0.59 percentage points** had a paired 95% interval of **−2.93 to +1.76**, below the preregistered two-point target even at the upper end. Selective gained 13 wins and lost nine against unconditional, a difference of **+0.78 points** (−0.98 to +2.54). The selective rule passed the initial screen and failed confirmation. [Confirmation score and gate decisions](confirmation-summary.json) · [All 1,536 confirmation games](confirmation-games.jsonl.gz)

## 512-board confirmation

| Opponent field | Stock wins | Unconditional wins | Selective wins | Selective minus stock, pp (95% interval) | Selective minus unconditional, pp (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers, 256 boards | 62 | 64 | 63 | +0.39 (−2.73 to +3.91) | −0.39 (−2.34 to +1.56) |
| V8 and two specialists, 256 boards | 100 | 91 | 96 | −1.56 (−5.08 to +1.95) | +1.95 (−1.17 to +5.08) |

On 170 of the 234 eligible boards, the forecast accepted the card. The focal player recovered 146 exact sites. Rivals excluded two sites by settling adjacent to them. On the 64 declined opportunities, the unconditional player bought the card and saw a rival take six sites directly and block three more with adjacent settlements. The gate declined 40 opportunities for slow recovery, 20 for immediate rival access and four for a one-road race. The riskier group had more rival interference. At accepted positions, buying the card still won **49/170** versus **52/170** for settling immediately. At declined positions, it won **20/64** versus **24/64**. All three players matched on the 278 other boards. [Outcome and recovery distributions by opponent field](confirmation-summary.json)

| Confirmation group | Focal eventual exact site after card | Focal by two following turns | Rival claimed or blocked site | Focal closed site by building next door | Open at end | Delivery odds (secured to other) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Accepted | 146/170 (85.9%) | 116/170 (68.2%) | 2 | 8 | 14 | 146 to 24 |
| Declined | 51/64 (79.7%) | 37/64 (57.8%) | 9 | 2 | 2 | 51 to 13 |

Against peers, the card-first arm recovered 69/84 accepted sites and 19/23 declined sites. Against the mixed field it recovered 77/86 and 32/41 respectively. On the first confirmation board where the selective rule gained a win (999342045), seat 2 deferred vertex 34, took it on the next turn and won. On the first board where it lost a win (999342001), seat 0 also regained its exact site, vertex 12, on the next turn. It finished on eight points while the original settlement-first play won. Recovering the vertex measures one part of the decision. A comparison of spending orders also needs their relative effect on later scoring. [Matched outcome records](confirmation-games.jsonl.gz)

## 256-board screen

The selective rule won **78/256**, unconditional card-first won **77/256**, and stock v8 won **72/256**. The selective player gained 14 wins and lost eight against stock. Its paired difference was **+2.34 percentage points**, with a 95% interval of **−1.17 to +5.86**. Against unconditional it gained six and lost five, for **+0.39 points** (−1.95 to +2.73). It passed the prespecified criteria to open confirmation. [Screen score](screen-summary.json) · [All 768 full games](screen-games.jsonl.gz)

| Opponent field | Stock wins | Unconditional wins | Selective wins | Selective minus stock, pp (95% interval) | Selective minus unconditional, pp (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers, 128 boards | 28 | 30 | 29 | +0.78 (−3.91 to +5.47) | −0.78 (−3.91 to +2.34) |
| V8 and two specialists, 128 boards | 44 | 47 | 49 | +3.91 (−1.56 to +9.38) | +1.56 (−2.34 to +5.47) |

The choice arose on 104 boards. The gate accepted 73 and declined 31. It projected slow recovery on 24, immediate rival access on five and a faster rival extension on two. When the gate accepted, buying the card won 27 games against 21 for settling. Where the gate declined, the unconditional arm bought the card and won 12 against 13 for settling. On the remaining 152 boards the three arms followed identical games from setup.

| Screen group | Focal eventual exact site after card | Focal by two following turns | Rival claim | Focal closed site by building next door | Open at end | Delivery odds (secured to other) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Accepted | 66/73 (90.4%) | 57/73 (78.1%) | 0 | 3 | 4 | 66 to 7 |
| Declined | 28/31 (90.3%) | 23/31 (74.2%) | 1 | 2 | 0 | 28 to 3 |

On board 999341033, the forecast gave site 52 a safe two-turn recovery in 22/32 hypothetical futures. Seat 0 bought a card on turn 30, settled there on turn 34, and won. Settling first lost. On board 999341023, the forecast gave site 39 a safe recovery in 31/32 futures. The focal player bought the card on turn 49, finally secured the site on turn 65, and lost. Stock won. These are the first gained and lost screen wins in board order. The realized single game after each decision includes later trades, moves and chance events. [Full game records](screen-games.jsonl.gz)

## What the comparison measures

The three focal players used released v8 with learned trade prices and the ordinary single offer window. The unconditional player switched its first eligible settlement to a development card. The selective player examined the identical choice and bought a card only when the exact site was projected to stay fundable and sufficiently safe. Every other decision followed stock v8. The two opponent fields contained equal numbers of each focal seat. The peer field used three stock v8 players. The mixed field used one stock v8, an ore–wheat–sheep specialist and a port specialist. [Policy and assumptions](../policy/README.md) · [Registered endpoints](PROTOCOL.md)

The 256 screen layouts and 512 reserved confirmation layouts were distinct from each other and from 1,979 earlier or development layouts. Each of the three complete games on a board used the same initial development deck, turn-indexed dice and indexed steals. The game loop checked each official legal action, every dispatched offer and the four terminal scores. The selective game had to match the unconditional game action-for-action if it bought the card, and stock if it kept the settlement. The site audit examined every player's later settlements, including those that permanently closed the target by the distance rule. An open site at game end was counted as unacquired. [Schedules and source hashes](freeze.json) · [Runner and scorer](run.py)

## Reproduction

Use the project's locked environment from the repository root. The score command checks every archived assignment and recomputes the field/seat-stratified paired bootstrap. The replay command also verifies the complete records for the two prespecified fields and both gate decisions. The play command runs all three games on every assigned board.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
script=docs/experiments/v8-conditional-settlement/arena/run.py
.venv/bin/python "$script" score
.venv/bin/python "$script" replay
.venv/bin/python "$script" play --workers 5
.venv/bin/python "$script" score --stage confirmation
.venv/bin/python "$script" replay --stage confirmation
.venv/bin/python "$script" play --stage confirmation --workers 6
```
