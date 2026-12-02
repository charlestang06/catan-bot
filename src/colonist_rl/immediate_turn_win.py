"""Compatibility import for :mod:`colonist_rl.planner.immediate_turn_win`."""

import sys

from .planner import immediate_turn_win as _implementation

sys.modules[__name__] = _implementation
