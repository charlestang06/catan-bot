# Does comparing negotiation prices increase wins?

The comparison changes the focal player's outgoing price decision from `purchase-market-v1` to `purchase-market-v2`. Before playing a challenger game, register the following assignments, outcomes and checks. The first strength experiment covers the whole panel. Candidate source and market history support freeze at launch. Any subsequent price-policy change requires a separate experiment.

## Boards and controls

Use all 512 board seeds 497620000 through 497620511. Pair each new challenger game with the archived full dynamic focal game from the original four-field arena. Reuse its focal seat, opponent seats and policies, settlement profile, development deck, indexed rolls and ordinal-indexed steals. Every seat uses the same released ordinary action and incoming response policy as its control. Opposing dynamic players keep the original pricing policy. CPU worker count affects wall-clock durations.

Each field contributes 128 boards. Each field/seat/profile combination contributes 16. The five development examples were offsets 0, 1, 6, 16 and 18. Report the 512-board result and a sensitivity calculation omitting these five, leaving 507 boards. The original panel and overall baseline results have already been published. A new board set would test generalization beyond them.

Authenticate the published archive and release. Reproduce all actions, offers and replies, purchases, dice, scores and the winner on eight control boards using the extended market history with the original policies. Fixed offsets 32, 37, 42, 47, 48, 53, 58 and 63 cover all four fields and focal seats under each settlement rule. Record these replays separately from the 512 strength comparisons. Score only after all 512 challenger games and the parity checks finish. Keep censored games, discrepancies and failed checks visible.

## Outcomes

The primary outcome is challenger minus incumbent focal win rate. Report raw wins, signed gains/losses on paired boards, a two-sided exact sign test of resolved discordant pairs, a 95% paired percentile interval from 20,000 bootstrap resamples within field, seat and settlement profile, and the range from assigning censored matches either way. A lower bound above zero supports a win-rate improvement on this panel. An interval spanning zero leaves the direction unresolved.

Secondary measures include victory points, construction/card actions, bank exchanges, purchases immediately following a deal, outgoing and incoming deals, total cards paid per card acquired on focal outgoing deals, first submitted 2:1 and 1:1 quotes, how many settle, and subsequent attempts and settlements. Denominators for first offers are turns with a focal offer. Count actual offers and settlements separately. Report the four opponent fields and settlement profiles descriptively.

At the first submitted challenger offer on each focal turn that pays one card for one, ask the incumbent for its quote on a private copy of the focal policy in that same position. When the incumbent would pay two for precisely the same resource, replay its original invitees' responses on copies of their policy state using the original arrival rule. Record whether it would have filled, then observe the real challenger settlement. A one-card saving at that position requires both prices to fill. Report the subset where the same seller fills both prices and the cheaper payment is contained in the expensive basket. These checks compare immediate transfers. They do not simulate the remainder of the game from each hypothetical price. Policies receive only their own observations. The original 512 control outcomes and the extra parity replays are counted once per strength pair.

Use content hashes for resumed files and preserve official game rows, source identities and scoring code. No interim outcome drives any change to the candidate, sample size or opponents.
