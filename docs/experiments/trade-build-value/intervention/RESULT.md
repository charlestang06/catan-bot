# Changing a single trade at the same game position

Among the 39 positions where both policies proposed different offers, the full championship forecast won 56 of 156 future games, the learned scorer won 52, and passing on that offer won 65. Changing only this offer gave a full-minus-learned win difference of **+2.6 percentage points**, with a 95% whole-board interval of **−3.3 to +8.8**. Passing led on point estimates against both policies. All three intervals include zero. These results apply to first disagreements on the learned trajectory. [Paired outcomes](summary.json)

| Single decision at the root | Wins / 156 | Offers accepted at distinct roots | First paid road on this turn | First paid development card on this turn | No paid build or purchase this turn |
| --- | ---: | ---: | ---: | ---: | ---: |
| Full forecast's offer | 56 | 23/39 | 36 | 59 | 61 |
| Learned scorer's offer | 52 | 15/39 | 44 | 19 | 93 |
| Pass on this offer | 65 | — | 13 | 7 | 136 |

Each offer received the same answer on that origin's four future tapes. The full arm's 92 accepted tapes represent 23 distinct accepted offers. The learned arm's 60 accepted tapes represent 15. After the first eligible proposal window, all three policies used **the same learned scorer**, including on all later turns. The full arm made more development purchases and fewer roads on the root turn. Funding and using a build on that turn gave no assurance of winning the game. [Terminal traces and first paid actions](cases.jsonl.gz)

| Paired comparison | First-arm only wins | Second-arm only wins | Win difference with 95% interval |
| --- | ---: | ---: | ---: |
| Full versus learned | 15 | 11 | +2.6 pp [−3.3, +8.8] |
| Full versus pass | 11 | 20 | −5.8 pp [−12.5, +0.6] |
| Learned versus pass | 12 | 25 | −8.3 pp [−17.1, +0.6] |

## Which positions qualified

The study froze 32 distinct boards and two scheduled seats per board. The two scorers first chose different offers on 39 of 64 trajectories, across 28 boards, at a median turn of 28. In all 39 cases they chose different resource baskets. In 20 their chosen recipients also differed. The other 25 games were followed to a terminal winner without a differing offer. The three-v5 opponent pool supplied 21 of 32 eligible assignments. The mixed pool supplied 18 of 32. In the three-v5 pool the full, learned and pass branches won 27, 28 and 28 of 84 respectively. The equivalent mixed-pool counts were 29, 24 and 37 of 72. These smaller pool splits are descriptive.

For each qualifying root, three copies were made of the same referee, public views, warmed policies and negotiation state for each of four chance tapes. Future draws used independent shuffles of the still-undrawn deck; both offers went to the real simulated recipient policy. Terminal runs checked 17,356 pairwise common-turn dice comparisons. Bootstrap draws resampled the 28 contributing boards with all selected seats and tapes attached. The 468 complete continuations arose from 39 observed choice points. [Frozen boards and chance tapes](manifest.json) · [Public observations, alternatives and earlier action-history hashes](roots.jsonl.gz) · [Reproduction](REPRODUCE.md)

## First changed decision

On the first qualifying board (198967000), seat one held two brick, one sheep and two wheat on turn 26. The learned model offered wheat to seat two for ore. The full forecast offered wheat to seat three for wood. The first recipient declined and the second accepted on all four tapes. Full spent the brick and wood on road 34. The other two arms had no paid purchase that turn.

Road 34 connected seat one to its only available settlement site. Vertex 24 touched wood 5 and wood 2, worth five unblocked dice pips combined, and had no port. The road left the player with a brick, sheep and wheat, one wood short of a settlement. In two continuations seat one settled vertex 24 on its next turn (turn 30). In a third it settled there on its following turn (turn 34). The site was still open on turn 34 in the fourth continuation. Seat one eventually lost all four tapes under all three choices. [Four authenticated road and settlement timelines](first-road.json)

## Who benefited from sending the offer

Across the 156 paired futures, the recipient chosen by the full forecast won 42 games when sent the offer and 31 when the proposer passed, a difference of +7.1 percentage points (95% board interval +0.6 to +14.0). Among the 23 roots where that recipient accepted, the corresponding counts were 36 and 25 in 92 futures, or +12.0 points (+3.0 to +21.2). These are exploratory comparisons of the same intended recipient across branches, with unadjusted intervals. The second comparison conditions on the observed acceptance decision. [Recipient outcomes by scorer and response](recipient-outcomes.json)

Sending an offer can change the game even if the recipient declines. Among the 16 rejected full offers, the winning seat changed in 19 of 64 paired futures relative to passing, including 14 where the proposer's win/loss outcome changed. In the frozen simulator, sending and declining advances the observation version twice and adds a public rejection event. Ordinary v5 play seeds its heuristic from the entire player-visible observation.

The first rejected-offer replay with a different winner shows the consequence. On board 198967000, seat two offered seat three a sheep for wheat on turn 19. Immediately after rejection, the hand, board, beliefs and legal menu matched the pass branch. After 17 identical subsequent choices, seat two traded four sheep for ore on turn 23 after the refusal and for wheat after passing. The physical state and legal menu still agreed. Recomputing v5's heuristic on the two observations reproduced both choices. The 48 common future dice rolls matched exactly. Seat one won after the refusal, and seat two won after the pass. The send/pass comparison measures both resource exchanges and the effect of the negotiation record on this seeded policy. [Authenticated rejected-offer replay](refused-offer.json)
