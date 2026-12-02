"""Compatibility import for :mod:`colonist_rl.planner.road_continuation`."""

import sys

from .planner import road_continuation as _implementation

sys.modules[__name__] = _implementation
