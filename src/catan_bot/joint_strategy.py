"""Compatibility import for :mod:`catan_bot.planner.joint_strategy`."""

import sys

from .planner import joint_strategy as _implementation

sys.modules[__name__] = _implementation
