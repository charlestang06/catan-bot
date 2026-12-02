"""Compatibility import for :mod:`colonist_rl.planner.public_turn_planner`."""

import sys

from .planner import public_turn_planner as _implementation

sys.modules[__name__] = _implementation
