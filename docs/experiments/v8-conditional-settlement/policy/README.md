# When can the player buy a card and still settle?

At the first otherwise-unprotected opportunity where stock v8 chooses a settlement over a legal development card and cannot pay for both directly, the experimental player buys the card if at least 16 of 32 hypothetical dice paths can fund the exact settlement by its second following turn before an extending rival can take or close the site. A rival already connected to the site or an adjacent legal settlement always triggers an immediate settlement. Each game gets one decision, including games where the forecast recommends settling. The ordinary v8 planner handles subsequent play. [Candidate](candidate.py) · [Prior unconditional rule and eligibility](../../v8-expansion-choice/card-forks/full-games/candidate.py)

**Own resources.** Pay the development-card cost first. For each of the existing planner's 32 fixed dice sequences, credit only the player's current settlements and cities. Cities collect twice and the current robber tile produces nothing. Check settlement affordability on the current turn, after four rolls and after eight rolls. Surpluses can be exchanged at the player's currently owned ports or at the ordinary bank rate. A port at the prospective vertex becomes usable only after the player builds there.

**Competition.** For each rival with an available settlement, examine the target and all adjacent distance-legal denial sites. If a rival needs one road and has a road piece, sample 32 hands from the planner's existing public-compatible hand range. Pair each hand with the same production dice used for the focal player. On each intervening rival turn, check affordability of both the road and settlement at that rival's own exchange rates. An empty compatible-hand range triggers settlement. The calculation uses public seat order, piece counts, board occupancy, and the focal player's observations of resource totals and beliefs.

Each recorded opportunity includes the stock and selected moves, exact target, prior destination, hand, visible points, number of paths affordable now, by one turn and by two turns, number of paths surviving the rival race, rival seat IDs, and the reason for the choice. The accepted and vetoed cases use the same opportunity boundary as unconditional card-first. Native legal menu objects, certified winning purchases and v8's learned trade pricing are preserved.

The forecast holds production, public road access and the robber fixed over eight rolls. It assumes bank exchanges can supply the requested ingredients. It assigns no advance benefit to the blind card, domestic offers, rival cooperation, a seven, or a rival developing a different network. Subsequent simulated play includes the normal trade and development rules. The 16-of-32 cutoff and two-turn window were set before collecting new outcomes.

The focused checks cover the first veto consuming the opportunity, repeated requests with equivalent menus, certified wins, a publicly disclosed rival hand that can fund both a road and settlement, a rival already connected, piece exhaustion, owned and unowned ports, and city production on a robber-blocked hex. [Tests](test_conditional.py)

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. .venv/bin/python -m pytest -q -p no:cacheprovider docs/experiments/v8-conditional-settlement/policy/test_conditional.py
```
