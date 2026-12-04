# Teaching V9 when to secure a contested settlement

Learned V9 secured **33 contested settlements**. Stock V9 secured **31**. Both won the same **19 of 64 paired games**. The learned policy changed stock's decision in two games, adding a point to the final score in each. Both were losses. The preregistered win criterion was unmet, so the learned selector remains experimental. [Protocol](PROTOCOL.md) · [Detailed results](results.json)

The original confirmation used the classic V9 strategy with direct pricing. On current main, that baseline is named `v9-direct-price`. The learned and fixed selectors use the same classic base. [Release integration replay](RELEASE.md)

## Fresh-board confirmation

The production multi-offer harness played 192 complete games across 16 new boards, rotating the focal seat four ways against one tournament-trained human proxy and two stock V9s. All games resolved within 4,000 steps. These win rates describe that simulated lineup. [Frozen assignments](confirmation.json)

| Policy | Wins / 64 | Paired wins gained / lost vs stock | All post-setup settlements | Contested claims (direct / one road) | Games with overrides | Mean decision / median game p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock V9 | 19 | — | 116 | 31 (9 / 22) | — | 27.8 / 99.7 |
| Hand-written priority | 18 | 0 / 1 | 117 | 31 (9 / 22) | 3 | 22.9 / 86.7 |
| Learned priority | 19 | 0 / 0 | 117 | 33 (10 / 23) | 2 | 22.3 / 86.5 |

*Direct* means a rival's existing roads reached the site or a legal adjacent blocker. *One road* means a rival needed an additional road. The counts measure realized focal builds. For learned versus stock, 30 contested sites were built on the same turn in both runs. Three contested vertices were unique to learned V9, and stock secured one other contested vertex. Among sites both variants built, none of the learned bot's contested claims came earlier.

- On board 942074109, seat 1, learned V9 chose a bank exchange over a development card and built directly contested site 28 on turn 55. Stock never settled there. Learned V9 finished with seven points to stock's six. The hand-written rule made the same pivot.
- On board 942074101, seat 3, both policies settled on turn 33. Learned V9 chose directly contested site 32 and stock chose directly contested site 11. Later, only the learned bot built at threatened site 34. It finished with six points to stock's five.

The 95% whole-board bootstrap interval for the learned-minus-stock difference in contested claims was [0.000, +0.078] per game, around an observed +0.031. For wins, all 64 paired outcomes agreed, so resampling these boards always returns zero. Assuming independent comparable boards, zero discordant boards out of 16 gives a one-sided exact 95% upper bound of 17.1% on the probability a new board contains any switched focal win. Against the hand-written rule, learned V9 gained one win and lost zero, a +1.56 percentage-point difference with a descriptive 95% board interval of [0.00, +4.69]. The hand-written rule versus stock was −1.56 points [−4.69, 0.00]. The small number of changed games limits what these outcomes establish.

Decision times exclude market proposals and include machine-load variation. Stock made 739 follow-up and 605 multi-recipient offers, and learned V9 made 739 and 602 respectively. The six-worker panel took 5 min 48 s from manifest to results. Replaying the extracted archive verified all 48 cached four-seat blocks in 0.53 s and reproduced the summary. [Timing](timing.json)

## What the policy learned

The model estimates the chance that a rival settlement will take a specific open vertex, or block it by building next door, before the focal player returns. It sees each rival's public card count and legal road connections, potential blockers' production, the site's production and port, and the number of rivals in reach. Card types held by opponents are hidden. The decision to act combines this learned risk with fixed production and spending rules.

For example, if two equally productive sites are available, V9 can take the one a rival is already connected to and leave the safer one for later. It can also reserve a site for the rest of the turn after an affordable connecting road or bank exchange. The public legal menu must allow the follow-up settlement. The original opening and proven winning lines still use V9's existing decisions. [Policy and feature definitions](../../../src/colonist_rl/planner/contested_sites.py)

The archive contains 60 human games with two to four seats. Of the 48 assigned to training, 46 contained eligible races. The fit used 2,283 site-windows with 89 observed denials. Three incomplete pass-to-return rounds were censored. On 12 held-out games, rivals denied 30 of the 157 sites the model flagged (19.1%) and six of the 713 it passed over (0.84%). The action threshold was 7.80% estimated risk. Site-window Brier score was 0.0362 versus 0.0397 for the training-rate constant. Resampling entire held-out games gives a descriptive 95% interval of [−0.0095, +0.0008] for the score difference. The same vertex can contribute multiple windows across turns. [Fit results](fit.json) · [STAC data, attribution and upstream terms](../../../datasets/stac-gameplay-v1/README.md)

## Reproduction

Run `.venv/bin/python docs/experiments/v9-learned-contests/train.py` from the repository root to refit the checkpoint from the bundled human games. The source-game IDs, input digests and checkpoint digest are in the fit results. The [original game receipts](confirmation.zip) preserve the historical runner's manifest, runtime identity, and all 48 cache blocks. To verify them and regenerate the published statistics, extract the archive into an empty directory and run the analysis on its panel and cache.

```sh
.venv/bin/python docs/experiments/v9-learned-contests/analyze.py \
  /path/to/extracted/panel /path/to/extracted/cache /tmp/contest-summary.json
```

Use [the release replay manifest](release-replay.json) to repeat the games with the explicit classic controls on current main. [Release check and commands](RELEASE.md)

The desktop Practice flag is `./integrations/jsettlers/play.sh --learned-contests`. The launcher's native-worker test checks its logged identity, two completed trades and a city build. [Practice launcher](../../../integrations/jsettlers/README.md)
