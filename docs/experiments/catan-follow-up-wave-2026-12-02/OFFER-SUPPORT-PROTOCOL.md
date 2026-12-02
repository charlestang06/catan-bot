# Incoming offer support protocol

Compare the existing heuristic proposer and a deterministic, recipe-aware proposer on boards
169140000–169140011. Each arm plays all four focal seats on each board against the same
three heuristic opponents. The focal player uses the current public turn planner with its
raw incoming response. Ordinary actions and incoming responses are unchanged in both arms.
Use the corrected simulator and its existing at-most-once-per-opponent-turn offer hook.
The rich arm consumes the original heuristic proposal's random draws before selecting its
own terms, so matching views leave the ordinary heuristic tie-break stream aligned.

The recipe proposer enumerates 1:1, 2:1, and 1:2 exchanges of distinct resources. It preserves
already legal builds and purchases and demands progress toward a public, geometrically
possible recipe. It uses its own hand and menu and the recipient's public hand total,
lower and upper resource bounds, and build geometry. For each eligible recipient,
approximate the bounded compositions with up to 12 evenly spaced ranks. Require the
recipient to afford the terms and gain recipe utility in at least one-quarter of these
compositions. Multiply the proposer's gain by the number of such compositions and divide
by the number of sampled compositions. Break ties by mean recipient gain, fewer cards
exchanged, and deterministic iteration order. Count cities and settlements at weight 3,
development purchases at 2, and roads at 1. A completed recipe gets three times its
weight, a recipe missing one card gets its weight, and other deficits earn zero.
A development card recipe represents access at sufficient resources when public
information leaves deck stock unresolved.

Log every focal offer, its exact directed terms, affordability and incumbent response.
Also record what the frozen score and build-aware vetoes would have done. Keep their
existing parameters. Sample the first affordable offer in each incumbent response
(accept/reject) by proposer score (within three public points of winning/earlier) stratum
for each arm, board, and focal seat. Add the first frozen build-aware veto per
arm, board, and seat if it falls outside those samples. Branch both exact responses
from the same pending offer in each of two common starting chance streams. Measure
the proposer through the end of their turn for public scoring and through the focal
turn for a win. Measure focal own VP and wins through the next focal turn. Stop on
earlier game termination. Stream pairs share starting randomness. They may consume
randomness differently after actions diverge.

An incumbent accept is consequential if at least one measured outcome has a nonzero
accept-minus-reject difference in a paired stream and no opposite-signed difference
in the other stream for that outcome. The rich proposer clears the support gate if it
reaches more boards with consequential incumbent accepts than heuristic H and reaches
at least six boards, three focal seat indices, and six exact directed give/receive terms.
Count each board once regardless of offers, seats, or paired streams.

A separate pilot of the frozen build-aware veto requires the support gate and
at least three boards, two distinct focal seat indices, and three exact directed terms
with harmful frozen-veto intercepts. A harmful intercept is an incumbent accept that
the frozen build-aware rule vetoes, where accepting improves proposer scoring or
winning in both streams and improves neither focal VP nor focal wins in either.
These thresholds measure opportunity coverage for a pilot. Effects represent this
offer generator and short continuation, with two streams per selected offer.
