"""Compatibility import for :mod:`colonist_rl.planner.robber_victim`."""

import sys

from .planner import robber_victim as _implementation

sys.modules[__name__] = _implementation
