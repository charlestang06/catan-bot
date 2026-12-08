"""An optional second look at a priced offer during the same turn."""

from dataclasses import dataclass, replace

from ..contracts import Action, DecisionContext, Observation, TradeOffer

TRADE_TIMINGS = ("single", "after-abstention", "after-refusal", "second-window")
_ECONOMIC_ACTIONS = frozenset(
    {
        "BUILD_ROAD",
        "BUILD_SETTLEMENT",
        "BUILD_CITY",
        "BUY_DEVELOPMENT_CARD",
        "MARITIME_TRADE",
        "PLAY_MONOPOLY",
        "PLAY_YEAR_OF_PLENTY",
    }
)


@dataclass
class TradeRevisit:
    """Track the first proposal decision until its single possible follow-up."""

    timing: str
    turn: int
    proposer: int
    first_offer: TradeOffer | None
    ready: bool = False
    refused_by: int | None = None

    def after_action(self, context: DecisionContext, action: Action) -> None:
        if self.turn != context.turn_number or context.turn_owner != self.proposer:
            return
        if context.kind == "TRADE_RESPONSE":
            if (
                self.timing in ("after-refusal", "second-window")
                and action.kind == "REJECT_TRADE"
                and self.first_offer is not None
                and context.offer == self.first_offer
                and action.offer_id == self.first_offer.offer_id
                and context.actor == self.first_offer.recipient
            ):
                self.refused_by = self.first_offer.recipient
                self.ready = True
        elif (
            context.kind == "PLAY_TURN"
            and context.actor == self.proposer
            and context.has_rolled
            and not context.free_roads
            and action.kind in _ECONOMIC_ACTIONS
            and (
                self.timing == "second-window"
                or (self.timing == "after-abstention" and self.first_offer is None)
            )
        ):
            self.ready = True

    def proposal_view(self, view: Observation) -> Observation:
        if self.refused_by is None:
            return view
        partners = tuple(p for p in view.context.eligible_partners if p != self.refused_by)
        return replace(view, context=replace(view.context, eligible_partners=partners))
