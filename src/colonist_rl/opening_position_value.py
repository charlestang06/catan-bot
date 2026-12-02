"""Compatibility import for :mod:`colonist_rl.planner.opening_position_value`."""

import sys

from .planner import opening_position_value as _implementation

sys.modules[__name__] = _implementation
