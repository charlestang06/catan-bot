"""Public Catan planning, tactics, and strategy policies."""

__all__ = ["PlannerPolicy"]


def __getattr__(name):
    if name == "PlannerPolicy":
        from .policy import PlannerPolicy

        return PlannerPolicy
    raise AttributeError(name)
