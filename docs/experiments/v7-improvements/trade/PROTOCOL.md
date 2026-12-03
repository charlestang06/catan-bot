# Isolating when to reopen domestic trade

The previous 256-board panel recorded 177 accepted second offers. In 140 cases the focal agent had abstained and then changed its position. A refusal preceded 33 and an accepted deal preceded four. These counts describe the opportunities. The full-game effect of enabling each trigger requires independently playing the alternatives.

Use v7 release 8a9f10fb, its pinned simulator, the original protected proposal generator, and the published full-second window scheduler. Score 256 fresh independent boards (941360000 through 941360255), one focal seat on each. Assign the ordinary hybrid, leader-premium hybrid, three v5 peers and mixed field cyclically in that order, rotating focal seats after each group of four. Give the four alternatives identical starting boards, development decks and turn-indexed rolls, under chance domain 941360. Each field has 16 trials per seat.

1. Base uses the release's once-per-turn opportunity.
2. After abstention allows the second check only after a first abstention followed by a paid road, settlement, city, development purchase, maritime exchange, Monopoly or Year of Plenty.
3. After refusal allows the second check only after a rejected first proposal. Exclude the refusing party from possible recipients.
4. Full second uses both previous triggers and a change following an accepted first deal, as originally tested.

Every second check consumes the one remaining opportunity even if it yields no proposal. Check only on the owner's ordinary post-roll action menu outside a free-road phase. Hold the pricing policy, recipient safeguards, opponents and observation contracts fixed. The three-v5 field uses peers at the original one-window cadence. Run every scheduled game to an engine-declared winner at ten or more points. Verify terminal scores, legality, common deck and roll prefixes. Record the public decision digest, focal offers and their purchase follow-through.

The prespecified primary comparison is after-abstention vs base on focal win rate. Also report after-refusal vs base, full second vs base and both isolated arms vs full second. The board is the unit. Report two-sided exact sign tests on discordant outcomes and 95% percentile intervals from 20,000 board bootstrap draws stratified by field. Use the same draws to evaluate capped (ten-point) focal VP as secondary; report per-field outcomes descriptively. A default-strength candidate needs at least +3 percentage points and a strictly positive pooled win interval on the primary comparison. Reserve seeds 951361000–951361255 and domain 951361 for independent confirmation if the primary candidate qualifies. Strength against humans is unmeasured.

Run from the repository root with the previous experiment files present and the clean release on PYTHONPATH. In a fresh directory, run study.py freeze, study.py run --workers 3, then analyze.py. Python 3.12+, the release's pinned Catanatron and NumPy are required. The normal run resumes per-board checkpoints. The consolidated journal is sufficient to repeat the score.
