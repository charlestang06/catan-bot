"""Compatibility import for :mod:`catan_bot.planner.army_award_defense`."""

import sys

from .planner import army_award_defense as _implementation

sys.modules[__name__] = _implementation
