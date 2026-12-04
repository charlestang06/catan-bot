# Off-turn counteroffers

`CounterMarket` lets an invited player answer with a new price. An invitation can go to one, two, or three opponents. Each invited player may accept, decline, or submit one counteroffer. The turn owner can choose a counteroffer, select a willing seller on the original terms under the proposer-choice rule, or cancel. With immediate settlement, the first acceptance of the original terms can close the negotiation while counters are outstanding. [Market](../../../src/colonist_rl/dynamic_counteroffers.py)

The sender of a counter gives cards from its own hand and can ask for any nonempty, disjoint basket. The market checks the sender's cards privately when it quotes. The turn owner may receive a price it cannot pay. The simulator rechecks both hands when the owner takes a price and records one bilateral transfer. Each counter has its own ID and a link to its parent invitation in the event journal. A superseded or withdrawn price cannot execute. Settling, cancelling, advancing the board, or expiring the invitation closes the entire group. Other players' willingness by itself transfers no cards.

In the executable example, seat 0 offers one sheep for one ore to seats 2 and 3. Seat 3 counters with one ore for one wood plus one sheep. Seat 2 accepts the original price. To exercise the counter path the script selects seat 3. Its payment consumes one wood and one sheep from seat 0's hand. Seat 2 keeps its cards and seat 0 retains the turn. The scripted selection verifies the protocol and makes no assumption about which price a trained buyer would prefer.

```python
from colonist_rl.contracts import Action
from colonist_rl.dynamic_counteroffers import CounterMarket

# game is a rolled FourPlayerGame at the seed-0 position used by the test.
market = CounterMarket(game, profile="proposer_selects", max_offers=3)
sheep, ore = (0, 0, 1, 0, 0), (0, 0, 0, 0, 1)
invitation = market.post(0, game.version, (2, 3), give=sheep, receive=ore)
alternate = market.counter(invitation, 3, give=ore, receive=(1, 0, 1, 0, 0))
market.respond(invitation, 2, Action("ACCEPT_TRADE", offer_id=invitation.quote_id))
payment = market.accept_counter(invitation, 0, alternate)
assert payment.observation.player_id == 0
```

Run `.venv/bin/python -m pytest -q tests/test_dynamic_market.py` from the repository root. The tests cover both settlement profiles and the case where an off-turn player asks for more than the owner can pay. [Executable fixtures](../../../tests/test_dynamic_market.py)

This optional simulator capability permits one active invitation, with one counter per addressed seat. The turn owner's offer budget counts the original invitation and bounds repeated rounds. The caller controls reply arrival order. Free-standing off-turn offers, counters to counters, and concurrent independent invitations require separate settlement rules. The large policy comparison uses its specified autonomous bidding and reply policies. These scripted cases do not measure an autonomous counteroffer policy's playing strength.
