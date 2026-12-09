"""Legal menu selection shared by saved positions and referee sessions."""

from collections.abc import Callable
from dataclasses import replace

from ...contracts import RESOURCES, Action, Observation, ResourceVector
from ...trades import validate_trade_offer
from ..errors import PerceptionError


def year_of_plenty_draw(action: Action) -> ResourceVector:
    """Count the exact resources selected for Year of Plenty."""
    return tuple(
        int(resource == action.resource) + int(resource == action.second_resource)
        for resource in RESOURCES
    )


def policy_observation(view: Observation) -> Observation:
    """Give the policy only draws that can be confirmed in the Colonist picker."""
    plenty = tuple(action for action in view.legal_actions if action.kind == "PLAY_YEAR_OF_PLENTY")
    if not plenty:
        return view
    bank = view.bank
    available = {
        action
        for action in plenty
        if action.resource in RESOURCES
        and action.second_resource in (None, *RESOURCES)
        and (
            bank is None
            or all(
                draw <= stock for draw, stock in zip(year_of_plenty_draw(action), bank, strict=True)
            )
        )
    }
    requires_two = (
        sum(bank) >= 2
        if bank is not None
        else any(action.second_resource is not None for action in available)
    )
    menu = tuple(
        action
        for action in view.legal_actions
        if action.kind != "PLAY_YEAR_OF_PLENTY"
        or (action in available and (not requires_two or action.second_resource is not None))
    )
    return view if menu == view.legal_actions else replace(view, legal_actions=menu)


def select_action(view: Observation, choose_action: Callable[[Observation], Action]) -> Action:
    """Select an action from the acting seat's supplied legal menu."""
    context = view.context
    if (
        type(view.player_id) is not int
        or type(context.actor) is not int
        or view.player_id != context.actor
        or not view.legal_actions
    ):
        raise PerceptionError("view must contain a decision for the observed seat")

    if context.kind == "TRADE_RESPONSE":
        offer = context.offer
        if (
            offer is None
            or not isinstance(offer.offer_id, str)
            or not offer.offer_id.strip()
            or offer.recipient != view.player_id
            or offer.proposer != context.turn_owner
            or offer.proposer == offer.recipient
        ):
            raise PerceptionError("trade response requires the recorded offer for this seat")
        reject = Action("REJECT_TRADE", offer_id=offer.offer_id)
        allowed = (reject,)
        if validate_trade_offer(offer, view, context):
            allowed += (Action("ACCEPT_TRADE", offer_id=offer.offer_id),)
        if reject not in view.legal_actions or any(
            action not in allowed for action in view.legal_actions
        ):
            raise PerceptionError("reply menu must match the recorded offer and the seat's hand")

    playable = policy_observation(view)
    if not playable.legal_actions:
        raise PerceptionError("view has no executable action for this seat")
    action = choose_action(playable)
    if type(action) is Action and action in playable.legal_actions:
        return playable.legal_actions[playable.legal_actions.index(action)]
    raise PerceptionError("policy returned an action outside the recorded legal menu")
