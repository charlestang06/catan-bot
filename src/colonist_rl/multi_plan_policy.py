"""Compatibility import for :mod:`colonist_rl.planner.multi_plan_policy`."""

import sys

from .planner import multi_plan_policy as _implementation

sys.modules[__name__] = _implementation
