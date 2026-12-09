"""Evaluate one archived Colonist decision from a verified player view."""

from collections.abc import Callable

from ...contracts import Action, Observation
from ..capture import CaptureObservation
from ..errors import PerceptionError
from .decision import select_action


def review_decision(
    capture: CaptureObservation, choose_action: Callable[[Observation], Action]
) -> Action:
    """Return a policy's choice for a recorded decision and its supplied legal menu."""
    if not capture.verified or not capture.stable:
        raise PerceptionError("review requires a verified, stable capture")
    return select_action(capture.observation, choose_action)
