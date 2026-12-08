"""Compatibility import for :mod:`catan_bot.planner.opening_position_value`."""

import sys

from .planner import opening_position_value as _implementation

sys.modules[__name__] = _implementation
