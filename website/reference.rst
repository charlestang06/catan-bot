Python API reference
====================

``colonist_rl.contracts``
-------------------------

The observation and action types shared by the simulator, policies, and
adapters. Resource vectors store counts in wood, brick, sheep, wheat, and ore
order. Trade offer baskets are oriented to the proposer.

.. automodule:: colonist_rl.contracts
   :members:
   :undoc-members:
   :member-order: bysource

``colonist_rl.board``
---------------------

Hex topology and rules as immutable Python records. A board identifies tiles,
vertices, and edges by integer index.

.. automodule:: colonist_rl.board
   :members:
   :undoc-members:
   :member-order: bysource

``colonist_rl.dynamic_market``
------------------------------

The simulator market manages offers, responses, and settlements for one game.
Policies propose a price and audience using :class:`~colonist_rl.dynamic_market.QuoteRequest`.
The game loop owns the :class:`~colonist_rl.dynamic_market.Market` and serializes its calls.

.. automodule:: colonist_rl.dynamic_market
   :members:
   :undoc-members:
   :member-order: bysource
