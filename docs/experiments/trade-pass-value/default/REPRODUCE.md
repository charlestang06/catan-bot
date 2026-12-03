# Test on the published default planner

The target is the published v6 planner at Git commit `06916b52874562dca96bb05420096add932fba4a`. Its default constructor enables `FundingPolicy` and instantiates the planner's regular city-saving and finish state. The preceding study ran the archived v5 planner. The local development checkout's v6 source also included unshipped changes to the simulator and other modules when this test began. All three arms in this panel load the exact same 115 files from the published Git revision. [Default change](https://github.com/charlestang06/colonist-rl/commit/06916b52874562dca96bb05420096add932fba4a) · [Source archive](planner-source.tar.gz)

The two experimental policies use the published `PlannerPolicy.act` on every initial placement, response and ordinary action. A separate policy instance lives for each seat through its entire game. V6's own protected price has first priority. If v6 passes, the previously trained fallback may propose a safe price for an additional road or development card. A blocked incumbent offer or a same-turn finish suppresses it. The pass classifier only sees the resulting safe, revalidated fallback. It can return that exact offer or withhold it. The experiment-only wrapper is available through `bridge.pass_planner()`. Importing the learned ranker from the prior study keeps the price weights and menu reproducible across experiments. [Optional policy](bridge.py) · [Published scorer](../../trade-scorer-replay/learned_trade.py)

Every comparison uses a complete independent game for each policy from the same frozen board, focal seat, opponent lineup, initial deck and turn-indexed chance tape. Half the boards have three v6 rivals. The mixed pool uses v6 and the same OWS and port specialist profiles as the earlier harder pool. All v6 players use the actual published decision seeding, including the public version and negotiation events on a refusal. This estimates what an opt-in price would do with the current default. The separate archive experiment also examines strategy when an otherwise irrelevant declined offer cannot change a heuristic random seed. [Protocol](protocol.json) · [First 81 boards](boards.json) · [Additional 128-board replication](replication-protocol.json)

## Fresh checkout

Use Python 3.11 or later with the repository's locked environment. Run from the project root. The corrected engine revision is `ecf931181b9a65bb4116a2153fb78c16f1438e00`. The default source archive was generated with `git archive --format=tar.gz 06916b52874562dca96bb05420096add932fba4a src`. The board freezer checks the extracted package against every archived source file and checks the installed engine commit.

```sh
uv sync --locked --extra dev
study=docs/experiments/trade-pass-value/default
runtime=runs/trade-pass-value/default-target
mkdir -p "$runtime"
tar -xzf "$study/planner-source.tar.gz" -C "$runtime"
export PYTHONPATH="$PWD/$runtime/src"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
.venv/bin/python "$study/freeze.py"
.venv/bin/python "$study/replication.py"
.venv/bin/python -m pytest -q "$study/test_bridge.py"
.venv/bin/python "$study/run.py" lock-controls
.venv/bin/python "$study/run.py" lock-pass
for panel in smoke pilot confirmation replication; do
  .venv/bin/python "$study/run.py" run --panels "$panel" --arms default learned pass --workers 4
  .venv/bin/python "$study/analyze.py" "$panel"
done
.venv/bin/python "$study/native_replay.py"
.venv/bin/python "$study/analyze.py" combined
```

The production control and unmodified learned scorer can run blind while the development model is fitting. Each atomic per-seat checkpoint authenticates its source lock, board, layout, lineup, seat and chance. The smoke excludes all four seats from reported evaluation effects. The replication was required before any outcome was examined. It follows the original 64-board confirmation whatever the result. A combined estimate uses all 192 independent physical boards. Resampling retains every seat from each board. The single excluded smoke board has no uncertainty interval.

The archived case files record every focal proposal opportunity, decision latency, outgoing price and recipient reply, immediate next paid purchase that turn, terminal winner, setup, turn-indexed dice and an action-history digest. Every differing offer must arise on the same earlier history with the same protected decision. Pairs with no differing actual offer must have equal final traces and winners. Timing excludes verification and observation capture and will vary across machines. [Analysis](analyze.py) · [Independent smoke check](native-smoke.json)

The separate archive verifier checks every assigned board and seat, recovers wins, discordance and intervals from joint terminal outcomes, and reruns the saved withheld decisions from their public views and model coefficients. The runner saved one withheld observation per qualifying seat in the smoke and pilot. On subsequent panels it saved one only at seat zero of board seeds divisible by 32. The two confirmation blocks happened to produce zero saved veto views under this filter. The independent decision inspection below reconstructs the first actual veto on each block and verifies both predicted effects from the public observations and actor’s hand. To check the results using the archived cases, run the verifier and the first-offer breakdown with the same source environment.

```sh
.venv/bin/python "$study/verify.py" smoke pilot confirmation replication combined
.venv/bin/python "$study/first_outcomes.py"
```

The nine inputs to the pass classifier were identical under the two planner packages on 78 historical price alternatives from 39 previously published decisions. To reproduce this check, extract the older v5 package using the [v5 instructions](../../trade-build-value/REPRODUCE.md), then run `.venv/bin/python "$study/feature_parity.py"`. The comparison uses recorded views and both proposed prices at each origin. [Per-feature maximum differences](feature-parity.json)

For the pass rule, decision inspection selects the first confirmation divergence in board and seat order regardless of acceptance or winner. For learned pricing versus protected v6, it selects the first game in which the recipient accepted the first additional offer. Both selections replay two entire games, capture the actor's view at the offer, and record both the focal player's actions on that turn and the named recipient's actions on their next turn. Each terminal trace and winner must match the uninstrumented game. The inspection also recomputes the two model predictions directly from the standardized features and frozen slopes. [First withheld offer](confirmation/first-decision.json) · [First accepted additional offer](confirmation/first-accepted-learned.json)

```sh
.venv/bin/python "$study/inspect_decision.py" confirmation
.venv/bin/python "$study/inspect_decision.py" confirmation --comparison default
.venv/bin/python "$study/inspect_decision.py" replication
```
