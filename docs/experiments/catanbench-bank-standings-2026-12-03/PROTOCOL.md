# CatanBench bank spending and tournament standings

Evaluate the three existing policies on all 64 consecutive board seeds 8401200–8401263, independently of the earlier 16-board pilot and 32-board two-arm test. Run every arm to a winner on every board. Use one actual seat per board, assigned by seed modulo four, producing 16 appearances per seat per arm. Relative clockwise opponent order is fixed to native AlphaBeta, ValueFunction and Weighted Random. Policy versions share the board, initial setup conditions and a sequence of actual dice rolls generated independently of the players. Play proceeds normally after decisions diverge. Steals and later private outcomes have no separately keyed chance stream.

* Ordinary uses the current v6 funding policy.
* Forced commits to a 4-for-1 exchange funding a settlement at a site an opponent can reach now or with one more road, including sites that deny an adjacent settlement.
* Selective uses a directly connected rival site, preserves other spending plans, and chooses the cheapest available bank or port exchange. It may replace a pass or redirect a qualifying maritime trade to the contested build.

Domestic offers are disabled across all arms for native AlphaBeta compatibility. A geometric threat uses the public road network, without inspecting opponents' private hands. The target ranking and decision rules are inherited from the prior pilot. No policy is fitted on this panel.

Use the repository's score_table on all four terminal VP totals and the declared winner. Report wins, capped VP, mean finishing place, table VP share and fractional first through fourth credits. Compare arms within board, also reporting the subset where both lose. Resample whole matched boards 20,000 times for descriptive, metric-wise 95% percentile intervals. Results estimate this opponent lineup and trade regime. A single small interval or secondary metric is insufficient to establish overall superiority.
