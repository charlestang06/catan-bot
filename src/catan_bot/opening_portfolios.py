"""Compatibility import for :mod:`catan_bot.planner.opening_portfolios`."""

import sys

from .planner import opening_portfolios as _implementation

sys.modules[__name__] = _implementation
