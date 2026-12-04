# The learned price won 110 additional matched games

The tournament-trained offer policy won 559 of 1,536 games on the 384 frozen confirmation boards. The protected v7 proposer won 449. The learned advantage was **7.16 percentage points**, with a whole-board 95% interval of **+4.43 to +9.90**. The gain was +1.82 points [95% −2.86 to +6.51], clearing the registered −4-point deployment floor. [Registered rule](../PROTOCOL.md) · [Primary selection](../primary-verdict.json) · [All-adopters verification](../adoption/independent-verification.json)

| Win difference | Percentage points | Paired 95% interval | Simultaneous 95% interval | Left-only / right-only wins |
| --- | ---: | ---: | ---: | ---: |
| Learned − protected | +7.16 | +4.43 to +9.90 | +3.84 to +10.55 | 266 / 156 |
| Destination − protected | +6.84 | +4.10 to +9.57 | +3.52 to +10.22 | 261 / 156 |
| Destination − learned | −0.33 | −1.63 to +0.98 | −1.95 to +1.30 | 51 / 56 |

Each policy played every seat under the same physical board, chance seed and clockwise opponents. All 4,608 games reached a winning score. Intervals resampled complete boards 20,000 times. Pilot wins were 14, 20 and 19 respectively. [Confirmation counts and estimates](confirmation.json) · [Independent verification](confirmation-verification.json) · [Pilot](pilot.json) · [Development](development.json)

![Matched win differences and whole-board intervals](win-differences.png)

## What the extra trades bought

| Confirmation measure | Protected v7 | Learned | Destination |
| --- | ---: | ---: | ---: |
| Offers sent / accepted | 3,905 / 2,699 | 11,514 / 6,731 | 11,433 / 6,685 |
| Additional offers sent / accepted after a protected pass | 0 / 0 | 7,541 / 3,956 | 7,442 / 3,912 |
| Median global turn of first paid purchase | 11 | 9 | 9 |
| First named setup destination acquired by paid settlement | 678 | 697 | 702 |
| Of those, acquired by global turn 40 | 467 | 511 | 528 |
| Median payment turn among those reaching the site | 32 | 31 | 31 |
| Proposal latency, median / 95th percentile, ms | 0.27 / 12.29 | 0.72 / 17.49 | 1.07 / 22.38 |

Every policy named a destination in all 1,536 assignments. In 52 cases the focal player took it with the second setup placement. Including those claims, the focal player reached the first destination in 730, 749 and 754 games respectively. Destination repricing yielded five more paid arrivals than the learned policy, a paired +0.33 points [95% −0.33 to +0.98]. Timings in the table use global turns and live in-game proposal timings under the experiment's worker load. [Complete build, target and latency distributions](confirmation.json)

Across the 590 assignments where destination repricing changed a proposal, the **first changed offer** led to an immediate paid road in 181 destination games versus 60 learned games. It led to a development-card purchase in 58 versus 153. The paired win measure above includes all assignments. [Offer comparisons and route follow-through](confirmation.json)

## Three decisions on the actual game paths

- With two wood, a sheep and a wheat on turn eight, the learned policy and the destination policy gave seat one a wood for a brick. The accepted offer paid for edge 13, the next step toward settlement 12. Both agents settled there on turn 12. The protected proposer ended turn eight and took the site on turn 44. The focal seat won under all three policies. [Learned versus protected](confirmation-learned_minus_default-decision.json) · [Destination versus protected](confirmation-candidate_minus_default-decision.json)
- With settlement 46 in mind on turn 27, destination repricing offered seat four a sheep for an ore, predicting 2.75 own turns to fund the route if accepted. The learned price offered seat one a wheat for an ore, with an estimated 2.84 own turns. Seat four refused and seat one accepted. Both focal players subsequently used Monopoly and upgraded city 20 that turn. The refused path required one more maritime trade. Both settled the original target on turn 39 and won. [Public features, recipient replies and exact actions](confirmation-candidate_minus_learned-decision.json)
- With two wood and two wheat on turn 38, the destination price gave seat four a wheat for a brick. Seat four accepted and the proposer could now afford a road, but ended the turn without buying. The learned policy offered wood for brick to seat three. Seat three declined, and the proposer made a maritime trade. Seat two won both games. This was the earliest matched divergence with an accepted destination price and no paid purchase that turn. [Unconverted trade replay](confirmation-candidate_minus_learned-unconverted.json)

The inspection rule selected these decisions without using the winner. Each inspection reconstructed the same public state and replayed both arms to their archived terminal trace hashes. [Selection rules and reproduction commands](README.md)
