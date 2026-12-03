# Choosing a Monopoly resource by what it can buy

**Retain the stock declaration policy.** It agreed with the experimental valuation on all eight evaluated fresh Monopoly declarations. Four calls changed in games preselected for card availability, costing one original win. The human evidence includes one decision where taking fewer cards funded a settlement without a bank trade. [Fresh opportunities](opportunities.json) · [Conditional archive](archive-summary.json) · [Human evidence](human.json)

The candidate estimates how many of each resource the other players hold, then evaluates what each possible declaration can pay for now and one own turn later. Stock v8 already considers one representative hand, purchases, port trades and rival threats. This experiment changes the declaration using a distribution of public-compatible hands and a second spending opportunity. It can also play a held Monopoly just before stock would end its turn. Ordinary v8 chooses all subsequent offers, exchanges and builds. [Experimental actor](payout.py) · [Released Monopoly evaluation](../../../../src/colonist_rl/planner/monopoly_policy.py) · [Registered design](PROTOCOL.md)

## Fresh full games

Stock and the payout policy each won **28/80** games, 12/40 against three v8 peers and 16/40 at mixed tables. All 80 action and offer histories were identical. Nine boards had a four-through-nine-point turn where the focal player could legally play Monopoly, including two peer and seven mixed boards. There were eleven menus across those nine turns. Three preserved an earlier stock action and eight evaluated the card against stock. The registered 96-board confirmation stayed unopened. With zero focal win reversals in 80 independent assignments, the exact one-sided 95% upper bound on the chance of a reversal on a comparable board is 3.68%. [Board-by-board traces and outcomes](screen-games.jsonl.gz) · [Paired screen results](screen-summary.json)

In all eight resource comparisons, stock played Monopoly and the model also preferred the resource stock called. Seven were strict preferences. On board 811310047, wheat and ore received identical modeled value and the tie favored stock's wheat. The best signed advantage of any other declaration was exactly 0.000000 units, and the closest strict difference was −0.026527. Lowering the 0.12 override margin would therefore have produced the same choices with stock-favoring ties. No modeled decision involved a stock pass, so the 0.65 value for holding the card had no effect here. Board 811310001 accounted for all three other eligible menus, when stock went from eight to ten on turn 58 by building a road, making a maritime exchange and building the winning road. The detached baseline reproduced the entire stock trace on each of these nine boards. [All 11 menus and signed margins](opportunities.json)

## When the declaration changed

In the two earlier 96-board studies, 23 boards had already recorded a legal late-game Monopoly. We selected all 23 using availability and re-ran each complete stock trajectory against its archived hash. The candidate switched to a different Monopoly resource in four of the games. **Stock won eight and the candidate seven**, with zero gains and one lost focal win. The paired 95% interval for the difference was −13.04 to 0.00 percentage points in this selected cohort. Each changed move chose a resource with a smaller expected haul. The normal 80-board screen above measures the frequency of such decisions without selecting by card availability. [Paired archive outcomes](archive-summary.json) · [Complete game hashes, public forecasts and observed purchases](archive-games.jsonl.gz)

| Board | Stock → experimental declaration | Experimental haul | What the native player bought |
| --- | --- | ---: | --- |
| 999342218 | Sheep → ore | 2 ore | With sheep it built two roads and used three port exchanges. With ore it built road 53 and upgraded settlement 39 one own turn later. A rival won in both games. |
| 999342228 | Wheat → brick | 4 brick | Both branches built settlement 9 on the next own turn. Stock won on turn 84. The brick branch finished on nine and lost on turn 102. |
| 999342275 | Brick → ore | 3 ore | The actual ore paid for city 22 immediately. With brick, v8 built two roads and settled vertex 48 one own turn later. The same rival won on turn 68 in both games. |
| 811250002 | Wheat → brick | 4 brick | From nine points the candidate used a 2:1 brick port twice across its two turns. Both branches settled vertex 19 and won on turn 71. |

The lost game reveals the payout threshold behind the policy's preference. At seven points, the focal player already held two sheep and two wheat. The model gave five brick in seven of 24 scenarios. In those seven cases it exchanged four brick for wood and had one brick left to pay for settlement 9. The other 17 scenarios gave three or four brick and no point that turn. The actual Monopoly yielded four. Stock's wheat choice instead produced a wood exchange that turn. Both branches could pay for the named site on the next own turn. [Exact payout-conditioned purchase paths](loss-case.json)

The most frequent modeled route had no immediate purchase in all four changed games. Some sampled hands supported a more valuable purchase, which lifted the averaged score. On two boards the native player went on to build immediately even when the most frequent scenario had no purchase. The current deterministic planner can choose useful roads, trades, and exact sites beyond this model's projected routes. [Purchase-level forecast and actual native actions](delivery.json)

For the first three changed archive positions in schedule order, we froze three new sets of dice and steals per position. Both branches kept the original shuffled deck and history through the intervention. Stock won three of these nine continuations and the candidate won four. The extra victory came from the two-ore call on 999342218. Both choices won all three alternate futures on 999342228, the board where brick lost the original stock win. Both choices lost all three on 999342275. These results share just three underlying hands and positions. They show the sensitivity of a declaration to the ensuing game, and provide little precision about overall win probability. [Prespecified selection and pairing](SUFFIXES.md) · [Nine counterfactuals](suffixes.json)

## The human replay that distinguished the declarations

From four points in STAC league game `s2-league3-game5`, v8 called brick. The public model expected five brick, enough to exchange four for wheat and settle. The experimental player called wheat. It expected two wheat, enough to settle directly. Both declarations scored a point immediately in every one of 24 scenarios. The wheat choice yielded another 0.375 projected points on the next turn, compared with zero for brick. The human also called wheat, collected exactly two and built settlement 37. On the next own turn the human bought a development card, a purchase the model does not project. The model favored settlement 7 under both declarations. These observations distinguish agreement about the resource and resulting purchase from agreement about the site. [Human decision, candidate valuations and subsequent move](human.json)

All eight historical games with an eligible menu at four through nine known points contributed 28 playable decisions, including six actual Monopoly plays. The candidate changed three declarations. Action and resource agreed with the human on four of the six actual plays, compared with three for stock. On the two other changes the human chose a different action entirely. The earlier championship sample included 15 winners who used a bank or port trade after their final-turn Monopoly and before the last publicly recorded score, out of 17 winners who played the card that turn. The championship events establish that this sequence occurs, while the STAC records can identify particular resource calls and payouts. [Full STAC reconstruction](human.py) · [Championship action sequences](../../v8-routes-to-ten/finish/championship.json)

## What the model assumes

At a decision, draw 24 joint rival hands constrained by hand totals, resource supply, public lower and upper bounds and legal bank-exchange evidence. Favor hands close to each public belief's mean, with lower weights for deviations on resources having low variance. A fully observed bank determines the aggregate haul exactly. Candidate declarations share the same hands and hypothetical dice. Each considers the best funded route offered by the existing race planner, with city, settlement, one-road expansion or immediately scoring award choices. The planner spends the resources for maritime exchanges and construction, updates board geometry, then projects one more own spending turn with the four intervening rolls. The actor protects known winning actions and complete bounded public card proofs. [Payout distribution and actor](payout.py) · [Game actions and finite-bank checks](mechanics.json)

This calculation uses an approximation to the joint hand distribution. Its future dice belong only to the forecast. The robber stays fixed and opponents' intervening production is treated as recycled after each roll. Opposing builds or steals can change the result before the second purchase. Buying a development card, negotiating future domestic deals, and using all possible two-road award lines are outside the projected purchase menu. A declaration can also deprive another player of a win. The alternative only values the focal player's modeled purchases when it compares eligible declarations. Stock and the experimental actor still face all these possibilities in their native games.

## What to test next

Changing the margin alone would have changed none of the eight fresh declarations. A more informative comparison would measure the value of holding the card until the next own turn when stock wants to play it. Alternatively, test whether a smaller payout still leaves a specific purchase affordable on conservative outcomes, and how the cards left with the other seats change their chances to finish. Use the human wheat choice for a direct-funding example and the four-versus-five brick case for a missed threshold. Judge both by their frequency and final wins on unseen boards.

## Reproduction

Use the repository's interpreter and the source revision in the manifest. `study.py run --workers 3` plays the fresh panel, and `--stage archive` plays the boards selected by an earlier legal card menu. Stock is replayed separately on the first two fresh boards, every game with a changed action, and every archive board. A policy that never intervenes returns stock at every decision and shares its native trajectory. The paired checker verifies the original deck, overlapping dice, first differing native actions and all archived baseline hashes. [Schedules and source hashes](freeze.json) · [Paired game runner](study.py)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
lane=docs/experiments/v8-tactical-decisions/monopoly
.venv/bin/python "$lane/study.py" replay
.venv/bin/python "$lane/study.py" replay --stage archive
.venv/bin/python "$lane/human.py" check
.venv/bin/python "$lane/mechanics.py" check
.venv/bin/python "$lane/opportunities.py" check
.venv/bin/python "$lane/delivery.py" check
.venv/bin/python "$lane/loss_case.py" check
.venv/bin/python "$lane/suffixes.py" replay
```
