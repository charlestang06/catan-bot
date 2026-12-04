# Trading toward a purchase in four-player Catan

The dynamic trading policy is the default in the simulator and in JSettlers Practice. It won 186 of 512 matched boards against 160 wins for released V9 across four opponent lineups (+5.08 percentage points, paired 95% interval +0.39 to +9.77). The following human-game analysis and decision traces motivated the implementation. [Full-game results and feature comparisons](../dynamic-market-arena/README.md) · [Play a game](PLAY.md) · [Off-turn counteroffers](COUNTEROFFERS.md)

Give the player three independent choices when it negotiates. **What cards does it need for its next move? Who should see the price? After a reply, is another offer better than building, using a port, or waiting?** The released V9 submits one price to one opponent per own turn and offers one or two cards for one. The simulator already knows how to settle larger bilateral exchanges. The policy menu, turn budget, and handling of replies are separate places to extend. [Archived V9 policy and matched comparison](../dynamic-market-arena/PROTOCOL.md) · [Offer menu and budget](../../../src/colonist_rl/e2e_game.py) · [Simulator settlement](../../../src/colonist_rl/simulator.py)

## Which limits matter in human games?

In one Division 1 game, seat 1 paid ore to seat 3 for wheat, paid brick and sheep to seat 2 for another wheat, and immediately built a city. Across 105 games, **210 of 1,089 turns with a completed player trade involved two or more deals**. Sixty-two of those turns involved distinct partners, and 142 included a build or development-card purchase after the second deal. This describes the order of play. A later build alone does not establish which cards funded it. [Turn 21 example and full audit](human-audit.json)

The table counts how many of those 1,089 turns fit a proposal menu. For this calculation, the active player sends every offer and every offer succeeds. The replays record completed exchanges. Their original initiator, rejected prices, and invitation lists are unknown. Each basket size counts cards, including repeated resources.

| Maximum cards given / requested | One offer | Two offers | Three offers | Unlimited offers |
| --- | ---: | ---: | ---: | ---: |
| 2 / 1 (V9 prices) | 656 | 682 | 685 | 685 |
| 2 / 2 | 793 | 869 | 886 | 890 |
| 4 / 4 | 873 | 1,022 | 1,057 | 1,069 |

With V9 prices, even unlimited attempts raise coverage only from **60.2% to 62.9%**. Widening the request to two cards and allowing three submissions raises it to **81.4%**. That makes richer prices worth testing alongside retries. The four-player STAC wire logs separately show how often people actually asked twice. Of 183 turns with aligned proposals, 22 had multiple proposals and 16 of those approached multiple players. All 213 deduplicated four-seat offers in that source had one addressee. [Reproducible counts and source hashes](human-audit.json) · [Audit script](human_audit.py)

## What happens with V9 at the table?

**Reopen the negotiation.** On four matched development boards, only the focal V9 could submit up to three directed offers in the experimental arm. It made 54 second or third offers, completed 11 of them, and completed two trades on three turns. Only one accepted follow-up immediately added a new purchase kind to its legal moves. In that case it bought a development card. In another game it bought wheat for sheep, built a road, then sold wheat for sheep to a different opponent. The two domestic exchanges left its own net resource change at zero. The focal player won the same two boards under each rule. [Pilot, paired controls and turn journals](pilot.md)

**Let the opponents negotiate repeatedly too.** On eight fresh matched boards, all three rivals could make up to three offers in both arms. The focal V9 completed 35 of 100 offers when it stopped after one, and 61 of 209 offers when it could submit three. It completed multiple deals on 13 turns. It won **1/8** boards with one offer and **2/8** with three, gaining two wins and losing one when the policy changed. All 16 games reached a winner. Eight boards leave the effect on playing strength unresolved. [Shared-table experiment and paired games](shared-table.md)

**Invite a second player at the same price.** We replayed four other archived all-V9 games. For each of the 156 actual offers, we gave each potential recipient a separate copy of the same position, its own policy memory, and its own observation. The original target was willing on **56** offers. Including a backup selected *before* seeing any replies found a willing player on **66**. Asking all three found one on **67**. Seventeen prices had multiple willing partners. The backup ranked opponents by the fraction of plausible hands that could pay, then by lower public score and seat order. Each reply was elicited privately in isolation. In a live broadcast players could react to the audience or to each other's replies. Only the original games continued to a winner. [Offer-level results](partner-probe.json) · [Replay and control checks](partner_probe.py)

**Buy the two cards missing for a city.** We selected 22 positions from the four original V9 games using only facts the buyer knew before asking. Each alternative started with the same board, hand, and responder policies. V9 built zero cities on the remainder of those 22 actual turns. Asking once for both missing cards in exchange for two surplus cards produced one city. Up to three one-for-one offers produced six partial purchases and zero cities. Trying the bundle first, then up to two single-card offers, produced the same city and five partial purchases. On turn 35 of board 483100002, stock V9 traded wood for one ore and bought a development card. From that same position, the seller accepted wood and sheep for two ore, and the experimental buyer built its city. Whether that city was a better route to winning than the development card remains open. [Position selection, results and reproduction](goal.md) · [All 22 forks](goal-results.json)

An earlier timing experiment found that reopening after a refusal won 102/256 games versus 112/256 for the control. That experiment used different sellers, prices and conditions for asking again. [Timing experiment](../v7-improvements/trade/RESULT.md)

## One quote can have several recipients. One deal has two parties.

An invitation can address one, two, or all three opponents. Replies attach to a specific quote and a specific seat. Depending on the game, a positive reply either closes the deal or gives the proposer a willing partner to choose. In both cases the referee transfers cards once, between exactly two hands. Repeated exchanges with the same partner require fresh quotes. Active players can trade and build several times in one turn. [Official tournament action-phase rules, §3.0.6](https://www.catan.com/sites/default/files/2025-04/CATAN%20CWC%202025_Tournament%20Rules.pdf#page=5)

| Environment | Meaning of a positive reply | Consequence for the player |
| --- | --- | --- |
| Released V9 simulator | An affordable acceptance settles the directed offer immediately. | The game returns a new hand and legal move menu. |
| JSettlers Practice | The server settles the first legal acceptance of an offer and clears outstanding offers. The protocol supports a recipient mask and offers from other players to the turn owner. | The business of choosing whom to help happens when setting the audience. The V9 desktop adapter sends to one recipient. |
| Recorded Colonist interface | A check mark signals willingness. The proposer selects a willing partner on that offer's row to finish. Multiple rows can be visible. | Select or cancel a specific price. A check mark, silence, or a disappearing row alone does not prove a transfer. |

The local example supports either settlement rule with one open quote at a time. On a real simulator board, a scripted player starts with one wood and two sheep, offers wood for wheat to two opponents, then offers sheep for ore to all three. It buys a development card that same turn. In the confirmation test two sellers agree to supply ore, and only the chosen seller pays. The suite also checks withdrawal, expiry, stale replies, a two-for-two bundle and what each seat can observe. Reply arrival is controlled by the caller. Multiple simultaneous rows and off-turn counteroffers are design extensions. [Prototype](audience.py) · [Simulator tests](test_audience.py) · [Practice adapter](../../../integrations/jsettlers/java/colonist/jsettlers/PlannerBrain.java) · [Recorded Colonist interactions](../../colonist-controls.md#trading)

## How the player should choose its next offer

```mermaid
flowchart TD
    Hand["Observe hand, board and replies"] --> Compare{"Best use of this hand?"}
    Compare -->|Build, use port, or wait| Act["Play the chosen move"]
    Compare -->|Try a player trade| Quote["Choose cards and whom to ask"]
    Quote --> Replies{"Any willing partner?"}
    Replies -->|No| Hand
    Replies -->|First acceptance settles| Deal["Exchange with one partner"]
    Replies -->|Proposer chooses| Pick{"Choose a willing partner?"}
    Pick -->|Yes| Deal
    Pick -->|Cancel| Hand
    Deal --> Hand
```

1. **Start with a concrete move and its alternatives.** For a city, reserve the ore and wheat already held. Compare an immediate purchase, a legal port exchange, and holding. Generate prices for the whole shortage and for a useful first installment. The same logic can target a specific settlement or a road that opens a site. A proven win this turn takes priority.
2. **Price the first trade even if the second one fails.** For each possible partner, estimate what the deal lets both players do. Score the accepted hand with its best continuation, including failure to find the last card. Score a refusal with the hand intact and the remaining alternatives. Use the seller's public production, inventory bounds, and explicit replies. A late-game leader who can turn wheat into a winning city is a different customer from a trailing player offering the same price.
3. **Choose the audience as part of the move.** A directed offer can avoid funding a dangerous rival. A second invitee can find a seller under uncertain inventories. In first-accept play, any invited seat might take the deal. In proposer-choice play, compare the willing partners before selecting one. Evaluate plausible hands jointly when pricing several invitees, since the supply of a scarce card is shared.
4. **Replan after a reply or a material action.** On settlement, inspect the new hand and buy, exchange again, change goals, or end the turn. Suppress unchanged rejected terms while the relevant position is unchanged. A road, build, bank trade, or amended price can justify asking again. Stop when the best remaining negotiation has less expected value than acting now. A small offer budget bounds time and nuisance at human tables.

For an off-turn counteroffer, store the turn owner separately from the sender. A counter gets a new quote ID and a reference to the original terms. Only the turn owner can spend immediately. Where a platform allows overlapping quotes, identify every reply by game, turn, quote and seat, then recheck inventories at the authoritative settlement. Treat a timeout or a deal taken by someone else as an unresolved reply when fitting willingness. Actual replies, settlements, and the final winner are different training labels. The existing single-recipient V9 and neural replays can keep their original menu and identities under a versioned protocol. [Current trade contracts and validation](../../trades.md)

Generating every price and audience would make each decision expensive. With five resources, disjoint baskets and ample inventory, V9 has 70 distinct prices and three single recipients, or **210** offers. Allow up to two cards on both sides and seven possible audiences, and there are **1,610**. Up to four cards on both sides gives **28,000**. These are menu-size ceilings before affordability. Generate a shortlist from the missing ingredients and spendable surplus, include plausible port or resale continuations, then score audiences for those prices. Keep offering, taking a bank trade, building, and ending the turn in the same comparison.

## How to measure playing strength

Start with the demonstrated controls. Cross one versus three submissions with single-card versus two-card requests. Then measure the incremental effect of a second invitee at fixed terms and of planning a two-trade purchase. Use the same negotiation capabilities for every seat, with the control choosing the narrower strategy. Include reluctant opponents, willing traders, and mixed tables. Freeze the selected policy before an independent comparison with matched boards, seats, deck, dice and steal streams. Report terminal wins, paired gains and losses, uncertainty by physical board, and unfinished games. Count funded purchases, the partner's next purchase, abandoned chains, rounds of negotiation and decision latency to explain differences.

To reproduce the fixed-price partner experiment from the repository root, prepare a new runtime directory or use the path printed by an earlier preparation. The human audit and protocol tests run in the project's ordinary Python environment.

```sh
python3 docs/experiments/dynamic-trading/human_audit.py | cmp - docs/experiments/dynamic-trading/human-audit.json
.venv/bin/python -m pytest -q docs/experiments/dynamic-trading/test_audience.py
srcdir=$(.venv/bin/python tools/prepare_e2e_v9.py runs/dynamic-trading/partner-runtime)
env PYTHONPATH="$srcdir" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python docs/experiments/dynamic-trading/partner_probe.py --output /tmp/partner-probe.json
cmp /tmp/partner-probe.json docs/experiments/dynamic-trading/partner-probe.json
```
