# Recipe-aware incoming offers

The recipe-aware proposer cleared the predeclared offer-support gate. It exposed
consequential incumbent accepts on all 12 boards, compared with nine for heuristic H.
The frozen build-aware veto produced one harmful intercept, below the threshold for a
response pilot. [Predeclared protocol](OFFER-SUPPORT-PROTOCOL.md)

## Offer exposure

The corrected simulator resolved 96 source games, four focal seats per arm on boards
169140000–169140011. The focal planner used its incumbent responses throughout. The
three heuristic opponents used the proposed generator for at most one opportunity per
opponent turn, including offers to one another. The recipe generator compared 1:1,
1:2, and 2:1 exchanges using the proposer’s hand and legal menu and public recipient
hand totals, resource bounds, and board geometry.

| Focal offer exposure | Heuristic H | Recipe-aware |
| --- | ---: | ---: |
| Incoming offers | 142 | 500 |
| Affordable | 133 | 465 |
| Accepted by incumbent | 93 | 364 |
| Distinct directed terms | 20 | 92 |
| Distinct directed terms accepted | 19 | 80 |
| 1:1 / 1:2 / 2:1 offers | 142 / 0 / 0 | 245 / 140 / 115 |
| Incumbent accepts flagged by frozen score veto | 2 | 15 |
| Incumbent accepts flagged by frozen build-aware veto | 0 | 2 |

## Paired consequences

We branched 200 sampled affordable offers into accept and reject under two common
starting streams per offer, for 400 paired windows. We measured the proposer’s scoring
on the current turn and focal own victory points and wins through the next focal turn.
The sample included qualifying incumbent accepts and rejects in earlier and late score
strata, with a dedicated slot for the first build-aware veto in each game.

| Paired result | H cases | H boards | H board-seat games | Recipe cases | Recipe boards | Recipe board-seat games |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Proposer scoring or win changed | 16 | 9 | 16 | 24 | 11 | 22 |
| Focal points or win changed | 24 | 9 | 21 | 39 | 11 | 24 |
| Consequential incumbent accept | 22 | 9 | 21 | 35 | 12 | 26 |
| Harmful frozen-veto intercept | 0 | 0 | 0 | 1 | 1 | 1 |

Consequential incumbent accepts spanned all four focal seat indices in each arm and
covered 12 H terms versus 27 recipe terms. The pilot gate additionally needed harmful
frozen-veto intercepts on three boards, two focal seat indices, and three directed
terms.

Both frozen build-aware vetoes in the recipe arm appeared at focal seat 1. On board
169140000, the seven-public-VP proposer gave one wheat for two ore. The proposer
scored before ending the turn only after acceptance, in both streams. Focal points and
wins were the same for accept and reject. On board 169140011, the proposer gave brick
for wood and scored under either response in both streams. Acceptance gained the
focal player a point in one stream, and focal points were equal in the other. Only the
first case qualified for the pilot gate.

The generator changed the offers available during source gameplay, including offers
between opponents. The paired branches isolate the response at each sampled offer.
The earliest affordable offer in each stratum was a deliberately bounded sample, and
the short horizon and two streams limit what each pair says about longer-term effects.

## Reproduction

Run `PYTHONPATH=src python -m tools.trade_offer_support_study --out NEW_DIR --workers 2`
in the locked environment. The study recorded its source and topology hashes, exact
pending offers with their acting-player views, all focal responses, and paired outcomes
in `runs/follow-up-wave/trade/`. The summary SHA-256 is
`910bde8aa5017885a71163e3a2f6bc60b27004a37119b59022c735862c7d9294`.
