"""Public Catan planning, tactics, and strategy policies."""

__all__ = ["PlannerPolicy", "RivalResponsePlanner", "V9Policy"]


def __getattr__(name):
    if name == "PlannerPolicy":
        from .policy import PlannerPolicy

        return PlannerPolicy
    if name == "RivalResponsePlanner":
        from .rival_response import RivalResponsePlanner

        return RivalResponsePlanner
    if name == "V9Policy":
        from .v9 import V9Policy

        return V9Policy
    raise AttributeError(name)
