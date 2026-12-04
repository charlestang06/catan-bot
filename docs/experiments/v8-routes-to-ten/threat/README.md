# Can human positions calibrate the chance that a rival finishes?

On seven additional four-player human boards, the public scoring-route model ranked the winning rival first in **20 of 21** observable imminent-finish windows. The simpler championship lookup got all 21. These windows cover seven endings, viewed from three seats each. The route model assigned more informative probabilities to the full set of 443 end turns and achieved lower log loss (0.08576 versus 0.11477). Fitting a risk correction on twelve different human boards moved that figure to 0.08559. That small difference gives little practical reason to change the deployed decision rule. [Frozen design](PROTOCOL.md) · [Results by game and score band](results.json)

| Estimate | Four-outcome log loss | Any-rival Brier error | Correct rival / 21 |
| --- | ---: | ---: | ---: |
| Resources, production and seat order | 0.09434 | 0.02809 | 19 |
| Public scoring routes | 0.08576 | 0.02694 | 20 |
| Championship points and cards | 0.11477 | 0.03604 | 21 |
| Equal mixture of route and championship forecasts | 0.09197 | 0.02973 | 21 |
| Route forecast recalibrated on twelve human boards | 0.08559 | 0.02691 | 20 |

Probabilities are scored equally by game. Lower values are better for both errors. The routes-minus-resources log-loss difference was −0.00858, with a 95% bootstrap interval from −0.01568 to −0.00169 across these seven games. The comparable interval for the change in Brier error from recalibration was −0.000080 to +0.000026. The fitted intercept was 0.013 and slope 1.010 on the original log odds. The correction leaves the ranking among rivals intact.

| Highest visible rival score | Rival wins / end turns | Observed chance | Original route estimate | Recalibrated |
| --- | ---: | ---: | ---: | ---: |
| Six or fewer | 0 / 350 | 0% | 0.4% | 0.4% |
| Seven | 6 / 48 | 12.5% | 18.8% | 18.9% |
| Eight | 12 / 37 | 32.4% | 18.3% | 18.3% |
| Nine or more | 3 / 8 | 37.5% | 43.0% | 43.2% |

The earlier seven-game human split had seen a 78.5% forecast at nine or more, with three rival wins in nine windows. Two things changed between that estimate and the 43.0% here. The boards are different, and the earlier replay gave the actor its own private hand and a limited public event history. This analysis uses a spectator view and the public development-card totals across the full game. These samples give little reason for a blanket downward adjustment. At eight, the spectator model underestimated how often a rival would win. The table counts overlapping windows. A single finish can contribute to three of them. [Earlier human benchmark](../../v8-strategic-continuations/forecast/HUMAN.md)

The original twelve native-replay boards supplied 793 SQL end-turns with verified winners. Six of the other thirteen four-seat games could not establish a complete rotating sequence of normal turns and a scored terminal win. The seven eligible additional boards comprise one known league board, two known practice boards and four without a matched wire archive. All 25 boards and each exclusion are listed in the results. This samples historical four-player human play across different settings. [Public STAC gameplay, provenance and source terms](../../../../datasets/stac-gameplay-v1/README.md)

Only spectator information enters these forecasts. The board reconstruction recovers production, legal connected sites, one-road awards and Army eligibility. The acting player's private cards are withheld. The public deck size, total cards held and played Knights determine the aggregate remaining special cards. On all 756 overlapping native observations we compared the first nine public features of each rival. All columns agreed except projected income on two SQL boundaries where the source bundled a victimless robber relocation with ending the turn. There the SQL model uses the position before the recorded combined boundary. These forecasts describe who subsequently won when the human players made their own decisions. [Reproduction script](calibrate.py) · [Original native decision corpus](../../../../datasets/stac-decisions-v1/README.md)

Run `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-routes-to-ten/threat/calibrate.py check` from the repository root to reconstruct each observation, refit the two calibration parameters on the original twelve boards, and reproduce the results.
