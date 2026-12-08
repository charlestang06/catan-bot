"""Compatibility import for :mod:`catan_bot.planner.immediate_turn_win`."""

import sys

from .planner import immediate_turn_win as _implementation

sys.modules[__name__] = _implementation
