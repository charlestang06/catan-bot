"""Compatibility import for :mod:`colonist_rl.planner.destination_roads`."""

import sys

from .planner import destination_roads as _implementation

sys.modules[__name__] = _implementation
