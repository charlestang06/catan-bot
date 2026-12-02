# Minimum-spend Largest Army defense

The experiment tested a public rule for the current Largest Army holder
with the same guarded Knight/city parent in both arms. Ties preserve the
award. Before the holder's next turn, each rival can play at most one
Knight and can use only a development card held before their turn.
A tied rival with at least one unplayed card therefore has a possible
takeover. The type of any rival card remains unknown. A rival at eight
or more visible VP could win on the takeover using visible points alone.

When an exact own Knight is playable, the rule prioritizes it against
that visible winning threat. For other possible takeovers it allows
ordinary builds, trades and purchases before defending at END or before
another development-card play consumes the slot. A certified immediate
focal win stays first. In a safe round, the rule defers the parent's
Knight and re-ranks the remaining original legal actions unless playing
would release own production or there is public evidence of a steal
that could complete an available point build. From nine VP, the upper
hand bound is enough to preserve this chance. At lower scores the rule
needs evidence from the lower bound. Development purchases remain with
the ordinary parent. A fresh draw cannot cover a same-turn defense.

The runner and rule were frozen at `f4c3c250`. All four focal seats played
boards 169201000–169201011 using raw setup and the corrected standard
simulator with domestic offers disabled. Six even boards used three
heuristics and six odd boards used one heuristic, one fixed finish
player, and one fixed expansion player. Arms shared keyed dice, robber
steal randomness and a starting deck order within each board and seat.
The opponent tables used different board subsets.

Each board contributed at most its first affected seat's exact first
change. Two paired futures started from the real saved state. They
forced the two exact actions, used the respective policies through the
rest of that focal turn, and both reverted to the parent after it. The
audit measured continuous award retention until the next own turn or
earlier game end. It also measured held Knights at the next turn,
focal development buys, cards spent on building or trading, and actual
focal scoring through the end of the next own turn.

## Full-game results

All 96 games resolved. Every matched game kept the same winner. Across
48 pairs the rule changed five decisions, concentrated in two turns
and two games. The other 46 pairs reproduced the same setup, action trace,
dice and endpoint. Final Largest Army ownership was 13 games per arm.

| Opponents | Wins ordinary / defense | Mean final VP ordinary / defense | Knight plays ordinary / defense | Development buys ordinary / defense |
| --- | ---: | ---: | ---: | ---: |
| Combined | 11 / 48 · 11 / 48 | 6.875 / 6.854 | 134 / 133 | 273 / 272 |
| Three heuristics | 5 / 24 · 5 / 24 | 6.625 / 6.583 | 64 / 64 | 131 / 131 |
| Heuristic, finish, expansion | 6 / 24 · 6 / 24 | 7.125 / 7.125 | 70 / 69 | 142 / 141 |

The combined final VP difference was −.021 with a 95% whole-board
interval of [−.063, 0]. All 12 observed board win differences were zero.
The parent already plays a legal Knight when a tied rival can overtake.
The pilot therefore measured safe deferral on top of that parent.
The rule executed no new emergency plays. Across the treatment there
were 112 held-award decisions with a possible overtake, including seven
with a possible overtaking win on visible points. These are decision
counts and can include multiple observations on the same turn.

## Exact replays

| Across four paired futures from two roots | Ordinary | Defense |
| --- | ---: | ---: |
| Army held through next turn or earlier terminal | 4 | 4 |
| Rival won by taking Army before then | 0 | 0 |
| Focal gained a point through the next own turn | 0 | 0 |
| Knights played | 5 | 2 |
| Net resource cards paid in maritime trades | 15 | 12 |
| Resource cards paid for buildings | 4 | 4 |
| Development purchases | 0 | 0 |

On mixed board 169201005 in seat 0, the rule passed instead of playing
a Knight on turn 58. Both branches retained Largest Army and reached
the next own turn in both futures. The defense had two held Knights
instead of one in each. Both full games ended with the focal player
losing at eight VP. On heuristic board 169201006 in seat 3, the rule
deferred the same Knight four times on turn 97 while rolling, trading
and building a road. Neither mechanism future had both branches reach
the next own turn. Both full games lost, with final VP falling from
eight to seven under the rule.

The two live roots show how the rule can preserve Knight inventory.
Their scoring and win outcomes give little evidence for adding the rule
to the combined policy. Keep it experimental.

## Reproduction

The ignored `runs/multi-plan-wave/army-defense/` archive contains the
source bindings, 12 board packets, exact changed actions, paired
mechanism outcomes and the summary. Verification checked the packet
hashes, 4,605 shared full-game rolls, 46 unchanged trace identities,
and both sampled roots. All 51 focused tests and Ruff passed.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.army_award_defense_study --workers 2 --out NEW_DIR
```
