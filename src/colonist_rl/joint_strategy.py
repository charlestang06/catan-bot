"""Compatibility import for :mod:`colonist_rl.planner.joint_strategy`."""

import sys

from .planner import joint_strategy as _implementation

sys.modules[__name__] = _implementation
