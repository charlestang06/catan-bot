"""Compatibility import for :mod:`catan_bot.planner.robber_victim`."""

import sys

from .planner import robber_victim as _implementation

sys.modules[__name__] = _implementation
