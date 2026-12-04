# Can one stolen card prevent a development purchase?

On 64 additional stock boards, 57 produced a late robber decision and 34 offered a Monopoly decision for a player with four through nine points, including any hidden victory points known to that player. The observer evaluated all four seats. We enumerated the true random theft over those cards to get an exact conditional probability. [Design and eligibility](PROTOCOL.md) · [Per-victim probabilities and game outcomes](boards.jsonl.gz)

| Absolute error in disruption probability | Victim choices | Assume no disruption | One theft per public world | All thefts, equal world weights | All thefts, belief weights |
| --- | ---: | ---: | ---: | ---: | ---: |
| All eligible victims | 715 | 7.44 pp | 3.55 pp | 3.18 pp | 3.18 pp |
| Victim's exact hand was uncertain | 327 | 5.46 pp | 7.31 pp | 7.14 pp | 7.15 pp |

Of the 715 victim choices, 112 could fund the purchase before the theft and 81 had a positive chance of losing that ability. Enumerating possible thefts helped in the aggregate. On the 327 choices with uncertain hand composition, funding was rare enough that predicting zero disruption gave lower absolute error. On this subset the 95% board interval for belief weighting's change in error, relative to equally weighted worlds, was −0.10 to +0.15 percentage points. Actual roll income, opponent spending decisions and victim-specific tile effects remain part of the separate full-game policy test. [Paired errors and subset counts](summary.json) · [Full-game defense test](../robber/README.md)

In a follow-up analysis of the same saved forecasts, all 253 robber menus offered multiple distinct victims. On 77 menus the actual chance of breaking the purchase varied with the victim. The last two methods disagreed on the set of best victims only twice. This is an oracle comparison for one narrow objective, irrespective of whether a particular victim would buy, draw a winning card or win by a different route. [Victim ranking calculation](compare_victims.py) · [Exact menu counts](victim-rankings.json)

The same games produced **43 playable Monopoly turns from 34 boards**, or 215 possible declarations. The public legal menu and ledger established the full aggregate rival holdings exactly on 24 turns. The paired 95% interval for the difference was −0.033 to −0.001 cards. On the 19 turns with uncertain aggregate holdings it was 0.280 versus 0.248, with a difference interval of −0.067 to +0.006. What those cards are worth to the player depends on its purchases and the other three seats. [Public payout forecasts and referee labels](summary.json) · [Monopoly decision study](../monopoly/README.md)

Run `study.py replay` from this directory using the frozen release environment to check the board summaries and reproduce two qualifying stock games. Run `compare_victims.py check` with the project interpreter to verify the conditional ranking comparison.
