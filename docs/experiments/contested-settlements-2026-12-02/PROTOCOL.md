# Contested settlement screen

The main panel uses mixed opponents and all four focal seats on board seeds
202612020 through 202612043. The smoke board is 202612099. Chance seeds use
the board, focal seat and domain 221602. Both panels start after normal snake
setup. The study installs no opening continuation or settlement plan.

A valuable site has at least six printed dice pips. The focal player must
have a settlement piece and an existing connection or a legal one-road
extension on the public board. At least one rival must meet the same geometry
and piece conditions for the site itself or an adjacent vertex. Geometry
alone does not establish affordability. A direct contest requires an existing
connection for both players. Natural frequency is measured along a shared
reference policy, the pinned public turn planner with the immediate-win
guard and maximum immediate focal points across ordinary moves, including
Longest Road. The focal player resolves ties in favor of the planner when
possible. The mixed opponents use the pinned runner's existing strategies.

At each actual focal pass, predict denial of one site, ranking existing
connections first, then pips, then vertex ID. The horizon ends when the next
focal turn starts or the game ends. A rival settlement at the nominated
vertex is an exact claim. A rival settlement adjacent to it is a block under
the distance rule. Also count observed denials across all contested sites
at the pass. The fixed control gives each reachable rival a conditional
20% chance, with no use of road count or affordability. Seat order assigns
the probability of being the first to deny. The forecast reuses the prior
pilot's 12 public-hand and dice scenarios and clockwise spending proxy.
Only its site label changes to include distance-rule blocks. It uses the
actual pass for calibration and scores the shared incumbent as the only
focal action in the projected turn for decision comparison.

A decision can change when an original legal settlement would take a valuable
contested site the incumbent leaves open and both roots have the same maximum
immediate focal points. Both models rank those settlements by estimated risk
under the incumbent, then by pips and vertex ID. Both use a 16% intervention
threshold. A shared win takes priority. Replay a disagreement by cloning the
exact simulator state and chance tape. Force each arm's legal root, then use
the shared policy for the remainder. Compare the settlement outcomes before
the next focal turn, focal VP and wins. Later roots are screened on the
reference trace, so these are single-decision effects and can share a board
or reference game. A matched dice prefix, steal randomness indexed by turn,
and common development deck are held constant across each pair.

## Reproduction

From the checkout root, with the corrected engine available in the project's
virtual environment:

```sh
repo="$PWD"
study="$repo/docs/experiments/contested-settlements-2026-12-02"
source_dir=$(mktemp -d /tmp/settlement-source.XXXXXX)
git archive 50ee89dd5f5f89e4fa4ce72a6ffddd2e2e7cdf9d | tar -x -C "$source_dir"
git show 1c9c2d1184eb635707399d6503ec26ab3bb2fe71:src/colonist_rl/planner/rival_round.py |
  sed 's/s.target == self.site/s.target in self.claim_vertices/' \
    > "$source_dir/src/colonist_rl/planner/rival_round.py"
cp "$study/study.py" "$source_dir/tools/settlement_study.py"
cd "$source_dir"
PYTHONPATH=src "$repo/.venv/bin/python" -m tools.settlement_study screen "$study/reproduction"
"$repo/.venv/bin/python" "$study/summarize.py" "$study/reproduction"
```

The study manifests record the engine identity and SHA-256 hashes of the
runner and patched prior module.

The replay sensitivity check reconstructs the full public observation at
each saved split and reproduces both original action traces and outcomes.
It then changes the future dice and steal seed for eight additional matched
pairs per split using domain 221603. The development deck stays fixed at its
snapshot order. This is a within-position sensitivity check.

```sh
cp "$study/replay_sensitivity.py" "$source_dir/tools/settlement_replay.py"
PYTHONPATH=src "$repo/.venv/bin/python" -m tools.settlement_replay \
  "$study/reproduction" "$study/reproduction-replays.json"
```
