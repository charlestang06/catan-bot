"""Compatibility import for :mod:`colonist_rl.planner.race_to_ten`."""

import sys

from .planner import race_to_ten as _implementation

sys.modules[__name__] = _implementation
