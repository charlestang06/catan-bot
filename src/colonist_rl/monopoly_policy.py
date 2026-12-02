"""Compatibility import for :mod:`colonist_rl.planner.monopoly_policy`."""

import sys

from .planner import monopoly_policy as _implementation

sys.modules[__name__] = _implementation
