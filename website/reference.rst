Python API reference
====================

Start with :class:`~colonist_rl.contracts.Observation` for what a player
can see, :class:`~colonist_rl.contracts.Action` for what it can do, and
:class:`~colonist_rl.dynamic_market.Market` for exchanging cards.
The source links beside API entries open the defining lines in GitHub.
See the :doc:`turn guide <architecture>` for how they fit together.

Read an offer from either seat
------------------------------

.. code-block:: python

   from colonist_rl.contracts import TradeOffer

   # Seat 0 offers one ore for one brick to seat 2.
   offer = TradeOffer("example", 0, 2, (0, 0, 0, 0, 1), (0, 1, 0, 0, 0))
   pay, get = offer.for_player(2)
   assert pay == (0, 1, 0, 0, 0)  # Seat 2 pays one brick.
   assert get == (0, 0, 0, 0, 1)  # Seat 2 receives one ore.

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
