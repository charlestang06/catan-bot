"""Compatibility import for :mod:`colonist_rl.planner.army_award_defense`."""

import sys

from .planner import army_award_defense as _implementation

sys.modules[__name__] = _implementation
