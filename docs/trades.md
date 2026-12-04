# Optional trade models

The dynamic V9 player can pursue a purchase across several offers, price two-card bundles and invite a subset of the table. A quote consumes one submission. Each invited player receives its own private response menu. First-accept play settles immediately with one partner. In proposer-choice play, respondents signal willingness and the active player selects one. The simulator rechecks affordability and moves both hands in one exchange. An optional counteroffer API lets a respondent name a different price. [Play a game](experiments/dynamic-trading/PLAY.md) · [Market API](../src/colonist_rl/dynamic_market.py) · [Counteroffer example](experiments/dynamic-trading/COUNTEROFFERS.md) · [Matched evaluation](experiments/dynamic-market-arena/README.md)

The classic V9 preset `v9-negotiated` can open with one card and raise to two for the same requested card. It estimates which sellers would accept each price from public information. Even a refused offer uses one of the three submissions. If two submissions remain and paying the higher price would still leave every new purchase out of reach, it skips the cheaper probe to leave room for a second exchange. The trader remembers which sellers it has already asked at each price, including offers that timed out. Both the simulator and desktop Practice call the same Python policy. [Negotiated pricing](../src/colonist_rl/negotiated_pricing.py) · [Two replayed decisions](experiments/negotiated-pricing/positions/README.md)

`colonist_rl.trades` has no simulator or neural-network dependency. It consumes
immutable `Observation` and `DecisionContext` records. The observation contains
only the actor's exact hand, public information, and player-visible beliefs and
events. A trade model must never receive an engine object or opponents' hands.
The trade critic is independent of the PPO state-value critic.

The three structural protocols are:

```python
class TradeGenerator(Protocol):
    def propose(self, player_view: Observation, context: DecisionContext,
                max_candidates: int) -> Iterable[TradeOffer]: ...

class TradeCritic(Protocol):
    def score(self, player_view: Observation, context: DecisionContext,
              offers: Sequence[TradeOffer]) -> list[TradeAssessment]: ...

class TradeController(Protocol):
    def choose(self, player_view: Observation,
               context: DecisionContext) -> TradeDecision: ...
```

A critic returns exactly one immutable `TradeAssessment` for each supplied offer,
with the original offer record. `benefit_relative_to_no_trade` is the actor's
expected benefit after accounting for acceptance, in the model's documented
units. It is a finite float. `uncertainty` is a finite nonnegative float.
`acceptance_probability` may be omitted, or lie in `[0, 1]`.
`benefit_if_accepted` is optional and finite. These last three fields are reported
as diagnostics; the default controller selects the largest expected benefit.

The controller always includes a zero-benefit no-trade candidate, represented
by an assessment whose `offer` is `None`. A negative or exactly zero trade score
selects no trade. Offers supplied to the critic retain the proposer's direction;
use `offer.for_player(player_view.player_id)` to obtain the actor's give/receive
vectors. Incoming affordability uses this same normalization.

`TradeDecision` is immutable and has `kind` (`ACCEPT`, `REJECT`, `PROPOSE`, or
`NO_OFFER`), `offer`, `context_version`, and an optional tuple of `assessments`.
`include_assessments=True` retains diagnostics, including the no-trade baseline.
The default leaves this tuple empty.

## Enabling models

```python
from colonist_rl.trades import TradeOrchestrator, validate_trade_decision

# generator and critic are any objects implementing their respective protocols.
controller = TradeOrchestrator(
    generator=generator,
    critic=critic,
    enabled=True,
    max_candidates=32,
    timeout_seconds=0.1,
    binary_callback=lambda observation, context: policy_accepts(observation, context),
    include_assessments=True,
)
decision = controller.choose(observation, observation.context)

# Obtain a fresh observation immediately before the engine's atomic commit.
if validate_trade_decision(decision, latest_observation, latest_observation.context):
    engine_handle_trade_decision(decision)
```

The callback must return an actual `bool`: `True` accepts, `False` rejects.
Adapt a learned policy's action to a boolean before returning. No callback means
reject. A callback exception, malformed result, or timeout also rejects.

Models are disabled by default, even if supplied. They can be enabled
independently: `TradeOrchestrator(critic=critic, critic_enabled=True)` assesses
incoming offers without any generator. Explicit `generator_enabled` and
`critic_enabled` values override the common `enabled` setting. Outgoing proposals
require both an enabled generator and an enabled critic; a missing model returns
`NO_OFFER`. An incoming critic failure uses the binary callback. An outgoing
model failure returns `NO_OFFER`.

A critic can also be used directly: `critic.score(view, context, offers)` requires
only these public records and can be backed by an independent network, a
heuristic, or an external service. Direct callers are responsible for validating
the inputs and outputs; the orchestrator provides that boundary.

## Validation and limits

Both resource vectors must have five nonnegative integer entries, each side
must contain at least one resource, and no resource can be both given and
requested. The actor must have the resources it gives. Both parties must exist
and differ. An outgoing proposer must be the current rolled turn owner, the
context must be `TURN` or the simulator's `PLAY_TURN`, and the recipient must be an eligible partner. An
incoming offer must exactly match the live `TRADE_RESPONSE` offer, including
its ID, parties, and terms. Only the actor's exact inventory is checked here;
the engine must check both inventories when it atomically executes a trade.

Generator output is validated and deduplicated by ID and by terms. The default
candidate limit is 32; at most `4 * max_candidates` source items are inspected,
even when an unbounded generator repeatedly emits invalid or duplicate offers.
`max_input_items` can override this inspection limit. Collection stops as soon
as the candidate limit is met and never exhausts an unbounded generator.

A decision budget defaults to 0.1 seconds for all stages combined. Incoming
scoring reserves 25% for the binary callback when present. Each plugin call runs
on a daemon worker; a stuck call cannot make shutdown wait. A per-controller
in-flight lock prevents repeated timed-out model calls from accumulating workers;
a separate lock protects the binary callback. A timed-out result is abandoned
and cannot alter the returned decision. Python threads cannot terminate a stuck
model or enforce a hard CPU/memory sandbox. Process isolation is appropriate for
untrusted plugins; the thread budget is a latency/fallback boundary for local
trusted models, with ordinary scheduling overhead.

Neither the controller nor a model transfers resources. Revalidation must use
the latest observation and happen at the engine's atomic commit boundary.
A changed version or a changed incoming offer invalidates the old decision,
even when the replacement offer reuses its ID. This rejects late responses.

<a id="goal-directed-planner-offers"></a>

## Priced planner offers

Standard V8 compares both players' visible victory points for every domestic
offer or reply. It considers partners at or below its own public score. From
the bot's side, the cards received must exactly fill the missing ingredients
of a road, settlement, city, or development card, and the bot must pay from
cards it can spare for that purchase. Piece supply, reachable sites and
public evidence of development-card stock determine which purchases qualify.
The usual pricing and winning-turn checks can still decline a qualifying deal.
Use `PlannerPolicy(exact_trades=False)` to reproduce V8's earlier trading rules.

In public games, v8 uses a learned proposer for some road and development-card
purchases. Python callers use `PlannerPolicy.propose(view)` on the same instance
that chooses their ordinary moves. To use only protected city and settlement prices, choose `--planner-pricing protected` or
`PlannerPolicy(learned_trades=False)`.

```sh
uv run colonist-rl simulate --candidate planner --games 4 --seed 189201001
```

The planner first prices immediate cities and connected settlements against
keeping the hand or making a legal bank trade. It considers the partner's public
ability to pay, build opportunities and possible scoring threats. If this stage
passes, its STAC-trained scorer can offer one or two cards for a missing resource
that unlocks a road or a development card. It compares what each side would
receive, the proposer's production and the partner's estimated holdings. A
legal bank trade that already funds the purchase takes priority.
[Full-game comparison and release checks](experiments/v7-trade-promotion/RESULT.md)

Before sending an offer, the planner checks for a proven win this turn,
including any winning route it has already started. In one replay it held one
brick, three wheat and two ore at eight points. Trading three wheat at its 3:1
port supplied the wood to build a road, take Longest Road and reach ten.
Offering brick and wheat for ore instead funded a city upgrade but left it
at nine. The planner withholds the player offer when it can certify the win.
[Replayed position](experiments/finish-protected-pricing/README.md)

The simulator gives the planner one proposal opportunity per turn and reports
`focal_offers` and `focal_offers_accepted`. Default v8 runs carry the
`+protected-pricing+conditional-logit-road-dev-v1+exact-need-v1` suffix in `candidate_identity`. Use `--no-planner-trades` to disable
focal offers, or pass `planner_trades=False` to the evaluation API. Heuristic
opponents can still propose trades. Native evaluation and explicit
`no_offers=True` protocols suppress all domestic offers.

For matched experiments, `--planner-trade-timing after-abstention` lets the focal
planner look again after passing and then paying for a build, trading with the
bank, or playing Monopoly or Year of Plenty. `after-refusal` lets it approach
another eligible partner after a rejection. `second-window` enables both
triggers and can also reassess after a completed trade followed by an economic
move. Each rule allows at most one additional lookup per turn. The ordinary
price and same-turn win checks run at each lookup. Python evaluations take the
same values in `planner_trade_timing`. [Tournament examples and paired games](experiments/v7-improvements/README.md)

Python evaluations accept `planner_pricing="learned"` or `planner_pricing="protected"`.
V8 checks both kinds of offer against same-turn wins using Road Building.
[Fresh v8 comparison](experiments/v8-pricing-at-scale/README.md)

Against the earlier hybrid pool, protected pricing won 170/384 games versus 131/384 with
outgoing offers disabled. The paired gain was 10.16 percentage points
(95% whole-board interval +4.69 to +15.63). The earlier one-for-one proposer
won 175/384 on the same boards. [Default decision and evidence](experiments/hybrid-pricing-default/RESULT.md)

With pre-roll Knights enabled, protected pricing won 123/384 matched games
against 105/384 for the earlier one-for-one proposer, a gain of 4.69 percentage
points (95% whole-board interval +1.30 to +8.33). On eight independent boards
the result was 41/128 versus 40/128. Both comparisons enabled domestic offers
for both policies. [24-board comparison](experiments/protected-price-confirmation/knight-crossed/RESULT.md) · [Eight-board check](experiments/protected-price-confirmation/knight-default/RESULT.md)

An earlier 16-board screen of the one-for-one proposer at revision `55ce2271` used
boards 189203001–189203016 and rotated the planner through all four seats.
Against three heuristic opponents, the planner won 20/64 games with the
option and 17/64 with focal proposals disabled. The difference was +4.69
percentage points with a 95% whole-board bootstrap interval of −6.25 to
+14.06 points. Of 105 offers, 74 were accepted and 73 immediately led to
a city or settlement.
