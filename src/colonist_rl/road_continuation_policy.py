"""Compatibility import for :mod:`colonist_rl.planner.road_continuation_policy`."""

import sys

from .planner import road_continuation_policy as _implementation

sys.modules[__name__] = _implementation
