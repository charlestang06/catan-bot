# Post-setup contested settlements

The public forecast improved predictions of rival settlement denial. It
changed only one equal-point decision across 96 reference games, and neither
action exposed the settlement to a rival in that position. This sample shows
no gameplay benefit attributable to predicting the settlement race.

## Natural frequency and actual claims

The main panel ran 24 boards with all four focal seats against mixed
opponents. It screened post-roll play after normal snake setup and used no
planned opening continuation. Four separate smoke games also resolved.

| Screen on the reference trace | Count |
| --- | ---: |
| Ordinary focal decisions | 4,405 |
| Decisions with a valuable site contested by public geometry | 860 (19.5%) |
| Decisions with a contest where both sides already had road connections | 271 (6.2%) |
| Focal passes | 2,170 |
| Passes with a contested site | 440 (20.3%) |
| Passes with an actual rival denial at the nominated site | 27 of 440 (6.1%) |
| Nominated-site denials by exact claim / adjacent settlement | 24 / 3 |
| Passes with any contested site denied | 28 of 440 |
| Denials across all geometric site-windows | 34 of 563, including 27 exact claims |

The 440 contested passes occurred in 72 games across all 24 boards. The
decision-level counts include repeated views of the same site. The geometry
screen allows an existing connection or one road and applies the settlement
distance rule. Affordability and build choice determine whether that reach
turns into an actual claim. For example, on board 202612021, focal seat 3
passed on turn 89 and seat 1 claimed vertex 14 before seat 3 returned. The
forecast assigned that exact claim window zero probability.

## Calibration

The endpoint was any rival denial of the nominated site before the focal
player's next turn or game end. All 440 passes had feasible public-hand
samples. Lower Brier scores are better.

| Metric | Legal-reach control | Public forecast |
| --- | ---: | ---: |
| Mean predicted denial | 23.3% | 7.0% |
| Site Brier score | 0.0862 | 0.0423 |
| Per-rival Brier score, 1,320 labels | 0.0278 | 0.0141 |

The observed site rate was 6.1%. The forecast-minus-control site Brier
difference was −0.0439, with a descriptive whole-board bootstrap interval
of [−0.0562, −0.0309]. A constant-rate benchmark estimated from the other
23 boards scored 0.0578. The forecast assigned zero risk to 337 sites and
missed six actual denials there. Ten sites forecast at 60% or higher averaged
80% predicted and 80% observed. The 35 sites forecast at 30% to under 60%
averaged 43.8% predicted and 28.6% observed. [Full calibration bins](summary.json)

## Equal-point decisions and matched replay

One reference position offered a legal contested settlement the incumbent
left open at the root with the same maximum immediate points. Both models
covered it and disagreed. On board 202612026, seat 0, turn 62, version 199,
the control put about 20% risk on vertices 19 and 21 and settled 21. The
forecast put zero risk on both and upgraded vertex 22 to a city. Each
opening action put the focal player at four points. Exact reconstruction
confirmed that both branches built the same settlement and city in reverse
order, then passed. Neither rival claim nor adjacent block occurred in
either branch.

On the original matched future, the control won with 10 VP and the
forecast finished with 6 VP. Across the original future and eight alternate
dice and steal seeds from the same position, each action won four of nine.
The control alone won once, the forecast alone won once, and seven pairs
agreed on whether the focal player won. The focal player secured the site
before any rival acted in every pair. The nine pairs probe sensitivity at
one position. They provide one observed disagreement across boards.
[Replay futures](replay-futures.json)

## Scope and provenance

The screen tests ordinary equal-immediate-point decisions where a legal
settlement could preempt a rival. It provides no decision-effect estimate
for road-first or trade-first plans. The prior spending proxy draws 12
public-consistent samples and approximates rival actions, including turn
order and resources. Its forecast treats the focal root as the last action
of the turn. The replay illustrates why that approximation matters when
both builds fit in the same turn. The experiment compares the full
forecast with a fixed legal-reach hazard and does not isolate the
contribution of each input. All games use simulator policies, so the
frequency and decision effects may differ in human play.

The archived chat “racing to score,” pilot commit `1c9c2d11`, and
award-control snapshot `d43cc745` establish the comparison. The earlier
settlement calibration saw zero claims and its high-confidence award
forecasts overpredicted. With shared immediate Longest Road logic, both
arms later won 12 of 32 and changed one of 242 forecast decisions. This
follow-up applies the same immediate-point and win logic to both settlement
arms, including any immediate Longest Road change.

The experiment pins source `50ee89dd5f5f89e4fa4ce72a6ffddd2e2e7cdf9d`,
corrected Catanatron `ecf931181b9a65bb4116a2153fb78c16f1438e00`, and board seeds
202612020–202612043, with 202612099 for smoke. Verification covered all
96 main games and four smoke games, both saved legal actions, matching
dice prefixes, and exact reproduction of the original paired traces.
Fourteen existing belief and direct-win tests passed on the pinned source.
Production planner defaults were outside the experiment.
[Protocol](PROTOCOL.md) · [Archived cases and manifests](case-data.tar.gz)
