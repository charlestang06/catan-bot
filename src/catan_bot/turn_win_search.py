"""Compatibility import for :mod:`catan_bot.planner.turn_win_search`."""

import sys

from .planner import turn_win_search as _implementation

sys.modules[__name__] = _implementation
