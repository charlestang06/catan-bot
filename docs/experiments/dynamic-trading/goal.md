# Buying two missing cards for a city

We found 22 qualifying city purchases while examining 163 first offer opportunities across four boards. Buying both cards in one exchange completed one city. Offering for one card at a time completed none, although it acquired one of the two needed cards in six positions. The combined buyer completed the same city as the bundle buyer and acquired one card in five other positions.

| Across the same 22 positions | Bundle | Singles | Bundle then singles |
| --- | ---: | ---: | ---: |
| Submitted offers | 9 | 40 | 38 |
| Accepted offers | 1 | 6 | 6 |
| Positions with no quote meeting the buyer's fundability check | 13 | 6 | 6 |
| Target city built | 1 | 0 | 1 |
| Still one card short | 0 | 6 | 5 |
| Still two cards short | 21 | 16 | 16 |

On board 483100002, turn 35, seat 1 held two wood, one sheep, two wheat and one ore. Seat 3 accepted one wood and one sheep together for two ore. Seat 1 immediately built its city. In the alternative sequence from that exact position, seat 3 refused sheep for ore, accepted wood for one ore, and refused another wood for the second ore. On the original unmodified V9 turn, seat 1 offered wood for ore to the same seat 3, completed that deal, bought a development card, and ended its turn. Across all 22 original turns V9 built zero cities, including at the preselected settlements. The bundle changed what purchase was possible on one observed turn. The relative game value of a city and a development card there remains unknown.

Eight positions lacked two ore, nine lacked two wheat, and five lacked one of each. In 13 positions the public-hand samples gave the buyer no candidate who could pay both missing cards at once. The six partial single-card purchases improved inventory but tied up surplus without completing the intended upgrade on that turn. The sample covers four boards. Later production, bank exchanges and game outcomes were outside these branches.

## Method

The experimental buyer reserves the three ore and two wheat needed for a city. It can spend any two cards beyond that reservation and asks only for cards still missing. Offers have equal card counts on both sides. These purchase rules let us compare negotiations that end with the same upgrade.

Three buyers start from each identical position and use the same ranking rule.

| Buyer | Offer opportunities |
| --- | --- |
| Bundle | Ask one player for both missing cards in a single two-for-two deal. |
| Singles | Send up to three one-for-one offers, recalculating after each reply. Two acceptances can come from different players. |
| Bundle then singles | Try the two-for-two deal first, then use at most two one-for-one attempts to fill the remaining gap. |

Each buyer samples plausible recipient hands from the acting player's public beliefs. It ranks terms first by the fraction of samples in which the recipient can pay and improves its one-roll purchasing power, then by affordability and estimated recipient benefit. Ties favor a lower-scoring opponent and then nearer turn order. The buyer stops after funding the city, exhausting its attempts, or finding no terms it believes a recipient can pay. It suppresses previously rejected recipient-and-price combinations. The policies use observations from their own seats, and the engine validates each agreement against the current hands.

We replay the four archived stock trajectories used in the [repeat-offer pilot](pilot.md). We examine the first opportunity to propose on each turn, take up to the first six eligible positions per board, then finish each replay and verify its full action trace. Eligibility requires an owned settlement, a city piece, exactly two missing cards, and two surplus cards. We skip positions with a proven win, an immediately available settlement, or enough surplus to buy both missing cards from the bank at the player's port rates. Each branch gets a copy of the same native game state and the four exact V9 policy instances as of that decision. The actual V9 recipient responds to each offer. When funded, the buyer submits a legal city action at the preselected settlement and checks that the engine placed the city. Otherwise the record reports whether one or two cards were still missing.

This measures trading specifically for a chosen upgrade. It holds the target, price size and recipient policies fixed. In a complete game, a player could choose a different project, combine a player trade with a bank exchange, play a development card, or decide that the proposed trade would help an opponent too much.

With `srcdir` set by the [pilot preparation command](pilot.md#reproduce) and the [pilot results](pilot-results.json) in place, run from the repository root.

```sh
env PYTHONPATH="$srcdir" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
    .venv/bin/python docs/experiments/dynamic-trading/goal_probe.py --workers 2 \
    --output /tmp/dynamic-trading-goals.json
```

[Research runner](goal_probe.py) · [Every root, offer, response and purchase outcome](goal-results.json)
