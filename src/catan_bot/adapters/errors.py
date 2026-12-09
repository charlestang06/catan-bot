"""Errors shared by observation ingestion and environment adapters."""


class PerceptionError(ValueError):
    """Input or a UI transition cannot be established unambiguously."""


class PerceptionPending(PerceptionError):
    """Rendered evidence is between states and can be sampled again without input."""


class InputNotDispatched(PerceptionPending):
    """A browser check failed before the click or drag could be sent."""
