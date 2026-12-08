"""Compatibility import for :mod:`catan_bot.planner.destination_roads`."""

import sys

from .planner import destination_roads as _implementation

sys.modules[__name__] = _implementation
