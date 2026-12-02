"""Compatibility import for :mod:`colonist_rl.planner.turn_win_search`."""

import sys

from .planner import turn_win_search as _implementation

sys.modules[__name__] = _implementation
