# Can the two-turn price identify positions where buying a card wins?

We rescored **99 previously studied positions** with the released pricer. Each has eight matched futures for buying a blind development card and eight for settling the affordable vertex immediately. The pricer chose the card on five positions. Those choices won **20/40**, against **22/40** for settling. Across all 99 positions, taking the priced action won **305/792**, against **307/792** for settling. The paired difference was **−0.25 percentage points** (95% board-bootstrap interval **−1.39 to +0.76**). [Scores and uncertainty](summary.json)

The margin is card-first minus settlement-first average points over the current and next two own turns. We compared its ranking of positions with the observed difference in eventual wins. The Spearman correlation was **+0.026** (95% interval **−0.183 to +0.240**). Buying the card won more futures on 22 boards, settling won more on 38, and 39 tied. Eight futures give a noisy estimate on each board. The archive provides little evidence that larger margins identify more profitable card purchases. [Per-position prices, win counts and card contributions](positions.jsonl.gz)

| Projected card advantage, in VP | Positions | Card-first wins | Settlement-first wins | Card minus settlement, percentage points (95% interval) |
| --- | ---: | ---: | ---: | ---: |
| At most −0.50 | 54 | 147/432 | 163/432 | −3.70 (−7.87 to +0.46) |
| Above −0.50 through −0.25 | 37 | 110/296 | 120/296 | −3.38 (−9.46 to +3.38) |
| Above −0.25 through the 1/32 override threshold | 3 | 0/24 | 2/24 | −8.33 (−25.00 to 0.00) |
| Above the override threshold | 5 | 20/40 | 22/40 | −5.00 (−25.00 to +15.00) |

## Why the pricer bought

**All five card decisions hinged on a Knight draw.** For each face we multiplied its estimated probability by the difference between its conditional card-line score and the settlement-line score. The contributions sum to the quoted margin. The Knight made the largest positive contribution on all five positions. Giving the Knight branch just the settlement score, with every other face held fixed, moves each quote below the existing purchase threshold. All five players had already played one or two Knights, and none held Largest Army. [Draw probabilities, contributions, Army counts and hands](positions.jsonl.gz)

The 43-position waiting-cost archive also recorded the actual first draw. When the matched deck had a Knight on top, buying won **67/184** futures and settling won **74/184**. Only two of those 43 positions triggered a card recommendation, and only five of their futures drew a Knight. Buying won two of those five and settling won three. The same position can appear several times in a draw group. [Recorded draws and paired winners](positions.jsonl.gz)

- **Buying worked on board 999243086.** On turn 49, seat 3 had played one Knight, as had its most advanced Army rival. The pricer valued a card at 1.539 against 1.411 for vertex 52, despite projecting 1.16 forgone wheat. The card won five futures against three. The player eventually secured the vertex in six. [Underlying matched futures](../../../v8-conditional-settlement/forks/boards.jsonl.gz)
- **Buying cost wins on board 999243005.** On turn 52, seat 2 had played two Knights against a rival maximum of one. A projected 50% Knight draw contributed +0.176 VP, enough to push the net advantage to +0.051 at vertex 11. The card won three of eight futures and settling won six. In the card arm, the player secured vertex 11 within two own turns five times, blocked it by settling next door twice, and lost it to a rival once. [Underlying matched futures](../../../v8-conditional-settlement/forks/boards.jsonl.gz)
- **A costly-looking delay worked on board 997781026.** On turn 15 the pricer favored vertex 52 by 2.000 to 1.076 and credited 0.385 points to its port. It gave the modeled buy-back plan a 100% chance of recovering within two own turns. After the forced card, ordinary v8 actually recovered that quickly once, and recovered eventually seven times. Buying still won six games against four. The two extra wins began with a Monopoly draw and a victory-point draw. [Actual draws, spending and outcomes](../../forks/games.jsonl.gz)

The examples cover both signs of the observed difference. All three share the same eight-future limit as the rest of the archive.

## What enters the comparison

The primary sample combines 56 positions from the [site-recovery study](../../../v8-conditional-settlement/forks/README.md) with 43 from the [original waiting-cost study](../../forks/README.md). Their terrain, tokens and harbors are unique. The former panel previously informed development of the pricer. The latter already evaluated its frozen decisions. These are retrospective results, reported separately from the larger fresh experiment.

| Archived sample | Positions × futures | Card calls | Always card | Always settle | Priced choice |
| --- | ---: | ---: | ---: | ---: | ---: |
| Site-recovery study | 56 × 8 | 3 | 147/448 | 179/448 | 178/448 |
| Original waiting-cost study | 43 × 8 | 2 | 130/344 | 128/344 | 127/344 |
| Earlier card-choice pilot | 20 × 4 | 0 | 27/80 | 23/80 | 23/80 |

The [earlier pilot](../../../v8-expansion-choice/card-forks/README.md) used four matched futures per position and three v8 opponents. Adding it gives 119 distinct positions and 872 paired futures. With each position weighted equally, the price-margin rank correlation becomes +0.116 (−0.076 to +0.301). The priced-minus-stock difference becomes −0.21 percentage points (−1.16 to +0.63). All intervals use 10,000 percentile bootstrap resamples of complete positions, carrying each position's observed paired outcomes together. The analysis holds card prices and the threshold fixed.

To reproduce, run the command below at the repository root. The verifier checks each source journal and the released scorer against their hashes, verifies both arms' terminal scores, common deck and dice, rejects duplicate physical layouts, and compares all 43 previously stored quotes to the rescored ones. [Analysis program](analyze.py)

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. .venv/bin/python docs/experiments/waiting-cost-pricer/extended/archive/analyze.py verify
```
