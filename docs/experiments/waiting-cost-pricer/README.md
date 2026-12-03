# What does it cost to delay a settlement?

**Keep waiting-cost pricing opt-in.** In the larger independent evaluation, the pricer and stock v8 won exactly the same **126/384** games. The earlier recovery rule won **119/384**. On seven separately sampled boards where the pricer changed the purchase, buying won 47/112 continuations against 43/112 for settling. The 95% position interval included a loss. [Full-game evaluation, championship and individual positions](extended/README.md)

The original 128-board screen gave the pricer **51** wins, stock v8 **49**, and the earlier site-recovery rule **51**. The priced gain over stock was **1.56 percentage points** (paired 95% interval **0.00 to +3.91**). It fell short of the prespecified two-point improvement. The original study stopped there. The subsequent larger evaluation used the reserved boards at the maintainer’s request. [Original screen and advancement criteria](arena/README.md)

The waiting-cost pricer compares buying an exact settlement now with buying a blind development card and trying to recover that vertex. It can be queried on a saved player observation or enabled in four-player games. In play it examines the first qualifying decision where v8 has chosen a settlement, both purchases are legal, and the hand cannot pay for both. The focal player must have 2–6 points and every rival at most eight visible points. Immediate wins and certified finishes take priority. [Planner integration](../../../src/colonist_rl/planner/policy.py)

The two rules reached the same 57 eligible decisions. The recovery rule bought 37 cards and the pricer bought six. In the six games where the pricer delayed, it eventually bought the exact settlement five times and did so within two own turns three times. It converted two stock losses into wins. Both were also wins for the recovery rule. Against three v8 opponents the pricer and stock each won 17/64. Against a mixed table they won 34/64 and 32/64 respectively. [Board-level results and decisions](arena/screen-summary.json)

On 96 other fresh boards, 43 reached the choice. Across eight matched futures per position, the pricer estimated **1.02** cards of forgone site production and **68.1%** exact-site recovery within two own turns. Actual figures were **0.97** cards and **70.3%**. Following the priced choice produced **127/344** wins and settling immediately produced **128/344**. The two-turn model describes the average economic cost more closely than it distinguishes the winning purchase. [Matched decisions, exact payment counts and example games](forks/README.md)

## Price one position

Run this from the repository root.

```sh
uv run colonist-rl price-wait --observation docs/experiments/waiting-cost-pricer/site-49.json --site 49
```

The example is a player-visible simulator position from board 999243002 in the previous study. Each quote gives the two scores, the card-first advantage, expected missed resource cards by type (wood, brick, sheep, wheat, ore), the marginal value of the harbor in victory points, the chance of recovering the vertex by the second subsequent own turn, and the estimated probability and value of each card face. The card-first value can include later building the settlement. The settlement-first value can include a later card purchase. [Example observation](site-49.json) · [Public pricing API](../../../src/colonist_rl/planner/waiting_cost.py)

On turn 55, vertex 49 produces wheat on a six and opens a 3:1 port. Settling scores **1.319** versus **0.984** projected points for buying the card first. The pricer estimates an 87.5% chance of recovering the site within two own turns. Waiting still costs 0.80 expected wheat, and access to the port adds 0.040 points to the settlement-first line. Road Building would score 1.792 points if drawn, but the player can assign it only a 6.7% draw probability. The decision is to settle. [Player observation](site-49.json)

## How the agent decides

Both plans use the same 32 eight-roll paths. The score is additional victory points already held, averaged over the end of the current turn and the next two own turns. This gives credit for earning a point sooner. The settlement collects its own unblocked production and can immediately use its trading rate. The card branch weights all possible faces before choosing and respects the first legal turn to play each card. A newly purchased Knight can clear the robber before that next roll. The model values a playable card through the purchases or awards it can deliver. It can include one follow-on city or compatible settlement. The agent buys the card when its expected advantage exceeds 1/32 of a point. The quote projects pursuing the deferred site. In play v8 keeps its existing route memory and makes subsequent spending decisions as usual, so actual recovery can differ. [Spending and production model](../../../src/colonist_rl/planner/waiting_cost.py)

The model uses only the player's hand, public buildings, roads, awards, rival hand sizes and resource beliefs, and visible development-card evidence. Native observations include lifetime Knight counts and a 64-event window. Older non-Knight plays beyond that window leave uncertainty in draw probabilities. When the bank is hidden, it uses representative rival hands to estimate available supply. Opponents within one road can deny the site. The forecast holds other rival production and spending behavior fixed, omits negotiated trades, steals and robber changes on sevens, and credits follow-on buildings with their points only. The resulting scores estimate near-term points. Eventual wins and actual payouts are measured separately in the simulator. [Registered decision forks](forks/PROTOCOL.md) · [Registered full-game comparison](arena/PROTOCOL.md)

## What recorded players did

On the same 47 purchase menus from 12 archived STAC league games, priced v8 matched the human's exact action 29 times, stock v8 matched 30, and the previous site-recovery rule matched 15. The new pricer gave 39 quotes. It changed one decision, buying a card when the human settled vertex 41. It preferred settling at both sites where the humans actually bought cards. At one of those sites, vertex 29, the player built a road after buying the card and settled the original destination four own turns later. That is twice the pricing horizon. Each archived menu was evaluated with fresh planner memory. These previously examined replays contain only the outcomes of the moves the players made. [All human comparisons](human.json) · [Reproduction](human.py) · [Both recorded card purchases](../v8-conditional-settlement/human/README.md)

The Season 35 Division 1 brick-port game illustrates why the quote includes actual trading rates. After securing the harbor, the player twice exchanged two brick for ore and immediately bought a development card. Their first card came before they had any legal settlement and falls outside this pricer's trigger. [Championship game and exact event sequence](../v8-conditional-settlement/brick-port/README.md)

All 47 STAC decisions occur after at least one historically ambiguous private outcome in the game. The archive reconstructs the acting player's view and labels the observed move separately. Treat agreement as a description of these 12 games. [Dataset construction and limits](../../../datasets/stac-decisions-v1/README.md)

## Next experiment

Keep the resource estimate as a feature. Test whether buying the card changes **which player gets to ten first** over a longer horizon. On decision board 997781000, the agent recovered vertex 28 in every card-first future and won two more of the eight paired futures when it settled immediately (seven wins versus five). In a recorded league game the human willingly waited four own turns for vertex 29. A fresh comparison should test four-turn card lines, including the timing of an Army claim and the closest rival’s next scoring opportunity. Compare them against this fixed pricer and stock v8 on new boards. [Matched decisions](forks/README.md) · [Human continuations](../v8-conditional-settlement/human/README.md)

## Cost to run

On 20 previously archived positions, each planner was replayed to the same decision with its full history and timed in six alternating pairs. An eligible priced decision took 44.4 ms median and 68.8 ms at the 95th percentile. Paired overhead was 36.6 ms median and 60.8 ms at the 95th percentile on the shared host. Process CPU overhead was 30.0 ms median. These timings exclude setup, cloning and observation decoding. Only the first eligible decision in a game incurs this calculation. [Raw measurements and source hashes](latency/results.json) · [Reproduce the benchmark](latency/benchmark.py)
