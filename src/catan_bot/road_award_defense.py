"""Compatibility import for :mod:`catan_bot.planner.road_award_defense`."""

import sys

from .planner import road_award_defense as _implementation

sys.modules[__name__] = _implementation
