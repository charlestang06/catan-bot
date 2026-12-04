# Does buying for Largest Army improve full-game wins?

**Keep the Largest Army candidate experimental.** It won **44/128**, tied the released waiting-cost pricer at **44/128**, and gained two wins over stock v8 at **42/128**. Both experimental players won the same games. The advantage over stock was **+1.56 percentage points**, with a paired 95% interval of **0.00 to +3.91** and an exact two-sided sign-test p-value of **0.50**. This missed the required +2 points and positive lower bound. [Paired effects and registered decision](summary.json)

| Opponents | Boards | Eligible positions | Stock wins | Released-pricer wins | Army-candidate wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 64 | 28 | 20 | 21 | 21 |
| V8, ore–wheat–sheep and port specialists | 64 | 28 | 22 | 23 | 23 |
| Combined | 128 | 56 | 42 | 44 | 44 |

The four-turn Army simulation ran at **11 of 56** eligible settlement decisions. The other positions kept the released quote. Of the pricer's five card recommendations the candidate kept three and reversed two, both to immediate settlements. No change between the two experiments altered whether the focal player won. On one of the two disagreements a different opponent won. The empirical paired win-rate interval for Army versus pricer is zero-width because every observed focal win outcome agreed. Under independent boards from the same opponent mix, a separate one-sided 95% upper bound on the frequency of any focal win/loss switch is **2.31%** (`1 − 0.05^(1/128)`). [All five purchase cases and realized continuations](decisions.json)

### What happened in the positions

- **Both additional wins over stock drew victory-point cards.** On peer board 998612020, buying on turn 28 delayed vertex 52 just one own turn. The focal player won on turn 68 without anyone claiming Largest Army. On mixed board 998612059, buying on turn 47 led to a focal Army claim on turn 55. A rival blocked the intended vertex on turn 62. The focal player held Army and won on turn 95 anyway. Both purchases were already selected by the released pricer. [Exact purchases and award transfers](decisions.json)
- **The two new decisions went in opposite directions on score.** On turn 57 at vertex 36 (998612023), the Army forecast reduced the card margin from +0.086 to −0.037 and settled. The older pricer drew a Knight, took Army on turn 61, recovered the vertex that turn and built a city on turn 73. A rival took Army on turn 74. Both arms lost to the same opponent, but the older pricer finished with seven points and the new candidate with four. On turn 61 at vertex 38 (998612102), the new forecast again settled. The older pricer bought a Knight and another opponent finished before it could play the card. Here settling finished on four points versus three for buying. [Both forecast margins, actual card faces and final scores](decisions.json)
- **A Knight can come too late even if the new forecast endorses it.** At vertex 23 on turn 81 (998612014), three players had each played two Knights and a rival had eight visible points. Both experimental players bought a Knight. The rival claimed Army and won on turn 83, before the focal player could play its new Knight. [Recorded board and public score](decisions.json)

Across all 56 eligible positions, stock claimed Army after the choice in five games, the released pricer in seven and the candidate in six. Endgame focal Army ownership was **6, 7 and 7** respectively. Focal players built a later city in **35, 36 and 35** games and purchased the initially chosen vertex in **56, 53 and 54**. Mean capped final scores on the full 128 boards were **7.453, 7.508 and 7.492**. These game-level results include the realized blind draws and subsequent decisions of all four players. [Full scoreboard](summary.json)

## Method

The 128 boards were played from setup with each of three focal players. They used the same released four-player v8 planner and trade prices. The two experimental players could substitute a blind card on the first eligible settlement purchase. The focal player resumed ordinary v8 after that choice. Each board fixed the draft order, physical layout, development deck, turn-indexed dice and indexed steals. Each policy made its own offers and played to a native winning score. The peer tables seated three other v8 players. The mixed tables seated one v8, one ore–wheat–sheep specialist and one port specialist. [Prospective protocol](PROTOCOL.md)

Each field had 16 independent boards per focal seat. We checked the complete schedule against 4,509 earlier physical layouts and verified separation from the independent 128-board position sample. The schedule was registered before collecting blind stock and released-pricer traces. The candidate and scorer were locked before viewing those outcomes. The scorer uses 20,000 whole-board paired resamples within field and seat. [Assignments and historical checks](schedule.json) · [Candidate and scoring code receipt](freeze.json)

The raw journal includes the winner, all four terminal scores, deck digest and dice, complete action-history digest, purchases, actual public Army transfers and focal card faces for each game. An eligible position records both public quotes, the first future focal Army claim and city, endgame Army ownership and the eventual fate of the initially affordable vertex. Its card-face entries are postgame observations unavailable to the policies. Rerunning the arena regenerates the full action and trade logs, checks the original legal moves, and reconciles both stock and pricer prefixes with the candidate's decision. [Complete-game journal](games.jsonl.gz) · [Paired comparisons](summary.json)

## Reproduction

Set a scratch directory outside the repository for the per-arm action traces. The two collection commands below may run independently. The remaining commands combine them into the published journal, verify all outcomes, and reproduce the prespecified example boards.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
dir=docs/experiments/largest-army-race/arena
scratch=$(mktemp -d)
.venv/bin/python "$dir/baseline.py" collect --work-dir "$scratch" --workers 4
.venv/bin/python "$dir/study.py" collect --work-dir "$scratch" --workers 3
.venv/bin/python "$dir/study.py" finalize --work-dir "$scratch"
.venv/bin/python "$dir/study.py" score
.venv/bin/python "$dir/positions.py" verify
.venv/bin/python "$dir/study.py" replay
```
