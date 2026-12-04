"""Public Catan planning, tactics, and strategy policies."""

__all__ = ["PlannerPolicy", "RivalResponsePlanner"]


def __getattr__(name):
    if name == "PlannerPolicy":
        from .policy import PlannerPolicy

        return PlannerPolicy
    if name == "RivalResponsePlanner":
        from .rival_response import RivalResponsePlanner

        return RivalResponsePlanner
    raise AttributeError(name)
